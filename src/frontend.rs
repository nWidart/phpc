use std::collections::BTreeSet;
use std::io::Write;
use std::process::{Command, Output, Stdio};

use crate::Result;
use crate::ir::{Body, Kernel, Program};
use crate::parser::{self, Token};

// Have the target PHP validate and tokenize the exact bytes we will rewrite.
const TOKENIZE: &str = r#"
$source = stream_get_contents(STDIN);
if (!class_exists(PhpToken::class)) {
    fwrite(STDERR, "the PHP tokenizer extension is required");
    exit(2);
}
// The real compilation reports scanner warnings with the actual filename.
$tokens = @PhpToken::tokenize($source, TOKEN_PARSE);
$result = [];
$prefix = true;
foreach ($tokens as $i => $token) {
    // Check the whole file, including later PHP blocks. Inserting bytes would
    // move __COMPILER_HALT_OFFSET__ relative to the payload on disk.
    if ($token->id === T_HALT_COMPILER) {
        $result = null;
        break;
    }
    if ($i === 0 && $token->id !== T_OPEN_TAG) $prefix = false;
    if (in_array($token->id, [T_CLOSE_TAG, T_INLINE_HTML], true)) $prefix = false;
    if (!$prefix || in_array($token->id, [T_COMMENT, T_DOC_COMMENT, T_WHITESPACE], true)) continue;
    $kind = match ($token->id) {
        T_VARIABLE => 'Variable', T_LNUMBER => 'Integer', T_STRING => 'Name',
        T_CONSTANT_ENCAPSED_STRING => 'Quoted', T_ENCAPSED_AND_WHITESPACE => 'Text',
        // Interpolation closes with the same token as a statement block.
        // Braces in literal text never affect the class nesting level.
        ord('{'), T_CURLY_OPEN, T_DOLLAR_OPEN_CURLY_BRACES => 'OpenBrace',
        ord('}') => 'CloseBrace', ord(';') => 'Semicolon',
        T_CLASS => 'Class', T_FUNCTION => 'Function', T_FN => 'Arrow',
        T_NAMESPACE => 'Namespace', T_DECLARE => 'Declare',
        ord('(') => 'OpenParen', ord(')') => 'CloseParen', ord(':') => 'Colon',
        T_IF, T_FOR, T_FOREACH, T_WHILE, T_SWITCH => 'Control',
        T_ENDIF, T_ENDFOR, T_ENDFOREACH, T_ENDWHILE, T_ENDSWITCH => 'EndControl',
        default => 'Other',
    };
    $result[] = [$token->pos, $token->line, $token->id === T_OPEN_TAG ? '<?php' : $token->text, $kind];
}
echo json_encode($result, JSON_THROW_ON_ERROR);
"#;

fn tokenize(source: &str) -> Result<Output> {
    let mut php = Command::new("php")
        .args(["-n", "-d", "display_errors=stderr", "-r", TOKENIZE])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    php.stdin.take().unwrap().write_all(source.as_bytes())?;
    Ok(php.wait_with_output()?)
}

// Only enter the first namespace. Discovery stops at its closing brace or the next namespace.
fn declarations(tokens: &[Token]) -> Option<(&str, &[Token])> {
    let header = ["<?php", "declare", "(", "strict_types", "=", "1", ")", ";"];
    let (start, rest) = tokens.split_at_checked(header.len())?;
    if !start.iter().map(|t| t.text.as_str()).eq(header) {
        return None;
    }
    match rest {
        [
            Token { text: keyword, .. },
            Token { text: name, .. },
            tail @ ..,
        ] if keyword == "namespace" => {
            if name == "{" {
                return Some(("", tail));
            }
            let (delimiter, body) = tail.split_first()?;
            matches!(delimiter.text.as_str(), ";" | "{").then_some((name, body))
        }
        _ => Some(("", rest)),
    }
}

pub fn compile(source: String) -> Result<Program> {
    parse(source)?.lower()
}

// A tokenizer fatal has no reliable filename or CLI exit semantics. Let Zend
// compile the original file and report the error on run and profile.
pub fn compile_for_run(source: String) -> Result<Option<Program>> {
    parse_for_run(source)?.map(Unit::lower).transpose()
}

pub fn parse_for_run(source: String) -> Result<Option<Unit>> {
    let output = tokenize(&source)?;
    if output.status.code() == Some(255) {
        return Ok(None);
    }
    Ok(Some(parsed(source, output)?))
}

pub struct Unit {
    pub source: String,
    pub vendor: bool,
    tokens: Option<Vec<Token>>,
}

pub fn parse(source: String) -> Result<Unit> {
    let output = tokenize(&source)?;
    parsed(source, output)
}

#[cfg(test)]
pub fn compile_with(source: String, inspect: impl FnOnce(&str, &[Token])) -> Result<Program> {
    let unit = parse(source)?;
    unit.inspect(inspect);
    unit.lower()
}

fn parsed(source: String, output: Output) -> Result<Unit> {
    if !output.status.success() {
        return Err(format!(
            "PHP parsing failed: {}",
            String::from_utf8_lossy(&output.stderr).trim()
        )
        .into());
    }
    Ok(Unit {
        source,
        vendor: false,
        tokens: serde_json::from_slice(&output.stdout)?,
    })
}

impl Unit {
    pub fn inspect(&self, inspect: impl FnOnce(&str, &[Token])) {
        if let Some((namespace, body)) = declarations(self.tokens.as_deref().unwrap_or_default()) {
            inspect(namespace, body);
        }
    }

    pub fn has_payload(&self) -> bool {
        self.tokens.is_none()
    }

    pub fn candidates(&self, report: bool) -> Candidates {
        // A fully qualified static call may refer to a later class in this file.
        let exports = self
            .tokens
            .as_ref()
            .filter(|tokens| tokens.iter().any(|t| t.text == "::"))
            .map(|_| parser::Exports::resolve(std::iter::once(self)));
        self.analyze(
            exports.as_ref().map(|e| e.imports(0)).unwrap_or_default(),
            report,
        )
    }

    fn lower(self) -> Result<Program> {
        let mut namespace = format!("Phpc_{}", crate::digest(self.source.as_bytes()));
        let mut selected = select(
            std::iter::once(("", &self)),
            vec![self.candidates(true)],
            &mut namespace,
        )?;
        Ok(Program {
            has_payload: self.has_payload(),
            source: self.source,
            helper_namespace: namespace,
            native: selected.pop().unwrap(),
        })
    }

    pub fn analyze(&self, imports: parser::Imports, report: bool) -> Candidates {
        let tokens = self.tokens.as_deref().unwrap_or_default();
        let mut skipped = (report
            && std::env::var_os("PHPC_INSPECT_SKIPS").as_deref() == Some("1".as_ref()))
        .then(Vec::new);
        let native = if let Some((namespace, body)) = declarations(tokens) {
            parser::functions(namespace, body, skipped.as_mut(), imports)
        } else {
            if let Some(report) = &mut skipped {
                parser::report_skipped(tokens, "unsupported_header", report);
            }
            Vec::new()
        };
        Candidates {
            kernels: native,
            cost: self.vendor || cost_model(),
            skipped,
        }
    }
}

pub struct Candidates {
    pub kernels: Vec<Kernel>,
    cost: bool,
    skipped: Option<Vec<parser::Skipped>>,
}

pub fn linked<'a>(units: impl Iterator<Item = &'a Unit> + Clone, report: bool) -> Vec<Candidates> {
    let exports = parser::Exports::resolve(units.clone());
    units
        .enumerate()
        .map(|(index, unit)| unit.analyze(exports.imports(index), report))
        .collect()
}

// Short scalar entries stay in Zend unless PHPC_COST_MODEL=0 asks for every
// eligible wrapper, for example to measure the native call boundary itself.
pub fn cost_model() -> bool {
    std::env::var_os("PHPC_COST_MODEL").as_deref() != Some("0".as_ref())
}

pub fn select<'a>(
    units: impl Iterator<Item = (&'a str, &'a Unit)>,
    candidates: Vec<Candidates>,
    namespace: &mut String,
) -> Result<Vec<Vec<Kernel>>> {
    let profile = crate::profile::validate(units, &candidates, namespace)?;
    let required = candidates
        .iter()
        .flat_map(|file| &file.kernels)
        .filter_map(Kernel::integer)
        .flat_map(|body| body.effects.bindings.iter().cloned())
        .collect();
    Ok(candidates
        .into_iter()
        .enumerate()
        .map(|(i, file)| file.select(&required, profile.map(|p| &p.files[i])))
        .collect())
}

impl Candidates {
    // Defer entry selection until every caller has expanded its callees.
    // A linked guard needs the original target wrapper even for tiny bodies.
    fn select(
        mut self,
        required: &BTreeSet<String>,
        profile: Option<&crate::profile::File>,
    ) -> Vec<Kernel> {
        let cost = self.cost;
        if cost || profile.is_some() {
            let mut keep = vec![true; self.kernels.len()];
            let mut reasons = vec!["observed"; self.kernels.len()];
            for (i, kernel) in self.kernels.iter().enumerate() {
                if required.contains(&kernel.name.to_ascii_lowercase()) {
                    reasons[i] = "binding";
                } else if cost && kernel.small_scalar() {
                    reasons[i] = "inline_only";
                    keep[i] = false;
                    if let Some(report) = &mut self.skipped {
                        report.push(parser::Skipped::inline_only(kernel));
                    }
                } else if profile.is_some_and(|p| p.entries[i].calls == 0) {
                    reasons[i] = "unobserved";
                    keep[i] = false;
                }
            }
            // JSON edges point backwards. Close response -> decoder -> consumer
            // before assigning compact IDs, even on an early exception path.
            for (i, kernel) in self.kernels.iter().enumerate().rev() {
                // Zero calls say nothing about trip counts on an unseen path.
                // Decide here so a retained JSON caller claims its dependencies
                // first, even when the consumer also contains a loop.
                if profile.is_some() && !keep[i] && kernel.has_loop() {
                    keep[i] = true;
                    reasons[i] = "unobserved_loop";
                }
                if keep[i] {
                    let dependency = match &kernel.body {
                        Body::Json(plan) => plan.consumer,
                        Body::JsonResponse { decoder, .. } => *decoder,
                        Body::Integer(_) => continue,
                    };
                    if !keep[dependency] {
                        keep[dependency] = true;
                        reasons[dependency] = "json_dependency";
                    }
                }
            }
            let mut ids = Vec::with_capacity(self.kernels.len());
            let mut next = 0;
            self.kernels.retain_mut(|kernel| {
                let i = ids.len();
                ids.push(next);
                if let Some(file) = profile {
                    file.report(i, keep[i], reasons[i]);
                }
                if !keep[i] {
                    return false;
                }
                // Both refer only to earlier kernels which must be retained.
                match &mut kernel.body {
                    Body::Json(plan) => plan.consumer = ids[plan.consumer],
                    Body::JsonResponse { decoder, .. } => *decoder = ids[*decoder],
                    Body::Integer(_) => {}
                }
                next += 1;
                true
            });
        }
        if let Some(report) = self.skipped {
            eprintln!(
                "{}",
                serde_json::to_string(&report).expect("serializable skip report")
            );
        }
        self.kernels
    }
}

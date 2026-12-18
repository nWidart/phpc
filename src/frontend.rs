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
    Ok(parse(source)?.lower())
}

// A tokenizer fatal has no reliable filename or CLI exit semantics. For run
// only, let Zend compile the original file and report the error itself.
pub fn compile_for_run(source: String) -> Result<Option<Program>> {
    let output = tokenize(&source)?;
    if output.status.code() == Some(255) {
        return Ok(None);
    }
    Ok(Some(parsed(source, output)?.lower()))
}

pub struct Unit {
    pub source: String,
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
    Ok(unit.lower())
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

    fn lower(self) -> Program {
        // A fully qualified static call may refer to a later class in this file.
        let exports = self
            .tokens
            .as_ref()
            .filter(|tokens| tokens.iter().any(|t| t.text == "::"))
            .map(|_| parser::Exports::resolve(std::iter::once(&self)));
        let native = self
            .analyze(
                exports.as_ref().map(|e| e.imports(0)).unwrap_or_default(),
                true,
            )
            .select(&BTreeSet::new());
        let digest = crate::digest(self.source.as_bytes());
        Program {
            has_payload: self.has_payload(),
            source: self.source,
            helper_namespace: format!("Phpc_{digest}"),
            native,
        }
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
            skipped,
        }
    }
}

pub struct Candidates {
    pub kernels: Vec<Kernel>,
    skipped: Option<Vec<parser::Skipped>>,
}

impl Candidates {
    // Defer entry selection until every caller has expanded its callees.
    // A linked guard needs the original target wrapper even for tiny bodies.
    pub fn select(mut self, required: &BTreeSet<String>) -> Vec<Kernel> {
        if std::env::var_os("PHPC_COST_MODEL").as_deref() == Some("1".as_ref()) {
            let mut ids = Vec::with_capacity(self.kernels.len());
            let mut next = 0;
            self.kernels.retain_mut(|kernel| {
                ids.push(next);
                if kernel.small_function() && !required.contains(&kernel.name.to_ascii_lowercase())
                {
                    if let Some(report) = &mut self.skipped {
                        report.push(parser::Skipped::inline_only(kernel));
                    }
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

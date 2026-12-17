use std::io::Write;
use std::process::{Command, Stdio};

use crate::Result;
use crate::ir::{CheckedOp, Kernel, Param, Program};

// Have the target PHP validate and tokenize the exact bytes we will rewrite.
const TOKENIZE: &str = r#"
$source = stream_get_contents(STDIN);
$tokens = PhpToken::tokenize($source, TOKEN_PARSE);
$result = [];
$prefix = true;
foreach ($tokens as $i => $token) {
    // Check the whole file, including later PHP blocks. Inserting bytes would
    // move __COMPILER_HALT_OFFSET__ relative to the payload on disk.
    if ($token->id === T_HALT_COMPILER) {
        $result = [];
        break;
    }
    if ($i === 0 && $token->id !== T_OPEN_TAG) break;
    if (in_array($token->id, [T_CLOSE_TAG, T_INLINE_HTML], true)) $prefix = false;
    if (!$prefix || in_array($token->id, [T_COMMENT, T_DOC_COMMENT, T_WHITESPACE], true)) continue;
    $result[] = [$token->pos, $token->line, $token->id === T_OPEN_TAG ? '<?php' : $token->text];
}
echo json_encode([hash('sha256', $source), $result], JSON_THROW_ON_ERROR);
"#;

type Token = (usize, usize, String);

fn tokenize(source: &str) -> Result<(String, Vec<Token>)> {
    let mut php = Command::new("php")
        .args(["-n", "-d", "display_errors=stderr", "-r", TOKENIZE])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    php.stdin.take().unwrap().write_all(source.as_bytes())?;
    let output = php.wait_with_output()?;
    if !output.status.success() {
        return Err("PHP parsing failed".into());
    }
    Ok(serde_json::from_slice(&output.stdout)?)
}

// Only enter the first namespace, and never search past other statements.
fn declarations(tokens: &[Token]) -> Option<(&str, &[Token])> {
    let header = ["<?php", "declare", "(", "strict_types", "=", "1", ")", ";"];
    let (start, rest) = tokens.split_at_checked(header.len())?;
    if !start.iter().map(|t| t.2.as_str()).eq(header) {
        return None;
    }
    match rest {
        [(_, _, keyword), (_, _, name), tail @ ..] if keyword == "namespace" => {
            if name == "{" {
                return Some(("", tail));
            }
            let (delimiter, body) = tail.split_first()?;
            matches!(delimiter.2.as_str(), ";" | "{").then_some((name, body))
        }
        _ => Some(("", rest)),
    }
}

fn kernel(namespace: &str, chunk: &[Token; 18]) -> Option<Kernel> {
    let t = chunk.each_ref().map(|token| token.2.as_str());
    let [
        "function",
        name,
        "(",
        "int",
        a,
        ",",
        "int",
        b,
        ")",
        ":",
        "int",
        "{",
        "return",
        lhs,
        operator,
        rhs,
        ";",
        "}",
    ] = t
    else {
        return None;
    };
    let param = |var| match var {
        v if v == a => Some(Param::First),
        v if v == b => Some(Param::Second),
        _ => None,
    };
    Some(Kernel {
        name: if namespace.is_empty() {
            name.to_owned()
        } else {
            format!("{namespace}\\{name}")
        },
        line: chunk[0].1,
        params: [a.to_owned(), b.to_owned()],
        op: match operator {
            "+" => CheckedOp::Add,
            "-" => CheckedOp::Sub,
            "*" => CheckedOp::Mul,
            _ => return None,
        },
        inputs: [param(lhs)?, param(rhs)?],
        on_overflow: chunk[13].0..chunk[15].0 + rhs.len(),
    })
}

pub fn compile(source: String) -> Result<Program> {
    let (digest, tokens) = tokenize(&source)?;
    if digest.len() != 64 || !digest.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("invalid PHP source digest".into());
    }
    let mut native = Vec::new();
    if let Some((namespace, body)) = declarations(&tokens) {
        for chunk in body.as_chunks::<18>().0 {
            let Some(function) = kernel(namespace, chunk) else {
                break;
            };
            native.push(function);
        }
    }
    Ok(Program {
        source,
        helper_namespace: format!("Phpc_{digest}"),
        native,
    })
}

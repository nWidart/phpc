use std::io::Write;
use std::process::{Command, Stdio};

use crate::Result;

// Have the target PHP validate and tokenize the exact bytes we will rewrite.
// The only possible candidates form a prefix of plain top-level declarations.
const TOKENIZE: &str = r#"
$tokens = PhpToken::tokenize(stream_get_contents(STDIN), TOKEN_PARSE);
// Inserted bytes would move __COMPILER_HALT_OFFSET__ relative to the file on disk.
foreach ($tokens as $token) {
    if ($token->id === T_HALT_COMPILER) {
        echo '[]';
        return;
    }
}
$result = [];
foreach ($tokens as $i => $token) {
    if ($i === 0 && $token->id !== T_OPEN_TAG) break;
    if (in_array($token->id, [T_COMMENT, T_DOC_COMMENT, T_WHITESPACE], true)) continue;
    if (in_array($token->id, [T_CLOSE_TAG, T_INLINE_HTML], true)) break;
    $result[] = [$token->pos, $token->id === T_OPEN_TAG ? '<?php' : $token->text];
}
echo json_encode($result, JSON_THROW_ON_ERROR);
"#;

type Token = (usize, String);

fn tokenize(source: &str) -> Result<Vec<Token>> {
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

#[derive(Clone, Copy)]
pub enum Op {
    Add,
    Sub,
    Mul,
}

impl Op {
    pub fn intrinsic(self) -> &'static str {
        match self {
            Self::Add => "__builtin_add_overflow",
            Self::Sub => "__builtin_sub_overflow",
            Self::Mul => "__builtin_mul_overflow",
        }
    }
}

pub struct Program {
    pub php: String,
    pub native: Vec<Op>,
}

pub fn compile(source: &str) -> Result<Program> {
    let tokens = tokenize(source)?;
    let mut native = Vec::new();
    let mut php = String::new();
    let mut cursor = 0;
    let header = ["<?php", "declare", "(", "strict_types", "=", "1", ")", ";"];
    // Keep scripts mentioning our reserved helper names entirely in Zend.
    if !source.to_ascii_lowercase().contains("phpc_native_")
        && tokens
            .iter()
            .take(header.len())
            .map(|t| t.1.as_str())
            .eq(header)
    {
        for chunk in tokens[header.len()..].as_chunks::<18>().0 {
            let t = chunk.each_ref().map(|token| token.1.as_str());
            let [
                "function",
                _,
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
                break;
            };
            if ![lhs, rhs].iter().all(|v| *v == a || *v == b) {
                break;
            }
            let op = match operator {
                "+" => Op::Add,
                "-" => Op::Sub,
                "*" => Op::Mul,
                _ => break,
            };
            let pos = chunk[13].0;
            php.push_str(&source[cursor..pos]);
            // ?? evaluates the original expression only when the helper returns null.
            php.push_str(&format!("\\phpc_native_{}({lhs}, {rhs}) ?? ", native.len()));
            cursor = pos;
            native.push(op);
        }
    }
    php.push_str(&source[cursor..]);
    Ok(Program { php, native })
}

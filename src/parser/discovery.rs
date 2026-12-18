// Continue after the original function/import/final-class prefix. Only this
// pass crosses arbitrary statements, so only absolute calls are eligible.
use super::{Kernel, Kind, Parser, Scope, Token};
use std::collections::HashMap;

#[derive(serde::Serialize)]
pub struct Skipped {
    function: String,
    line: usize,
    reason: &'static str,
}

// Exclude closures, "use function" and grouped imports. Include declarations
// returning by reference so their unsupported signature can be explained.
fn declaration(tokens: &[Token]) -> Option<&Token> {
    let (keyword, mut rest) = tokens.split_first()?;
    if keyword.kind != Kind::Function {
        return None;
    }
    if rest.first()?.text == "&" {
        rest = &rest[1..];
    }
    let [name, open, ..] = rest else { return None };
    (name.kind == Kind::Name && open.kind == Kind::OpenParen).then_some(name)
}

pub fn report_skipped(tokens: &[Token], reason: &'static str, report: &mut Vec<Skipped>) {
    for (i, token) in tokens.iter().enumerate() {
        if let Some(name) = declaration(&tokens[i..]) {
            report.push(Skipped {
                function: name.text.clone(),
                line: token.line,
                reason,
            });
        }
    }
}

// PHP's alternative control syntax admits declarations with no enclosing
// braces. Test the delimiter after the actual header, not a ternary, return
// type or a colon in a string. Else/elseif continue the same statement list.
fn alternative(header: &[Token]) -> bool {
    // TOKEN_PARSE guarantees a parenthesized condition for these keywords.
    let mut depth = 0usize;
    for (i, token) in header.iter().enumerate() {
        match token.kind {
            Kind::OpenParen => depth += 1,
            Kind::CloseParen => {
                depth -= 1;
                if depth == 0 {
                    return header.get(i + 1).is_some_and(|t| t.kind == Kind::Colon);
                }
            }
            _ => {}
        }
    }
    true
}

pub(super) fn independent(
    namespace: &str,
    tokens: &[Token],
    kernels: &mut Vec<Kernel>,
    mut skipped: Option<&mut Vec<Skipped>>,
    imports: super::Imports,
) {
    let no_callees = HashMap::new();
    let mut braces = 0usize;
    let mut controls = 0usize;
    for (i, token) in tokens.iter().enumerate() {
        let rest = &tokens[i..];
        match token.kind {
            Kind::OpenBrace => braces += 1,
            Kind::CloseBrace if braces > 0 => braces -= 1,
            // The first namespace's opening brace was removed with the header.
            Kind::CloseBrace => break,
            Kind::Control if braces == 0 && alternative(&rest[1..]) => controls += 1,
            Kind::EndControl if braces == 0 => {
                let Some(depth) = controls.checked_sub(1) else {
                    break;
                };
                controls = depth;
            }
            Kind::Function => {
                let Some(name) = declaration(rest) else {
                    continue;
                };
                let reason = if braces != 0 || controls != 0 {
                    "nested_scope"
                } else if i > 0 && !matches!(tokens[i - 1].kind, Kind::Semicolon | Kind::CloseBrace)
                {
                    // In particular, leave attributed declarations alone.
                    "unsupported_context"
                } else {
                    // No JSON patterns or unqualified calls after a gap:
                    // imports can redirect even a global builtin like intdiv.
                    let mut parser =
                        Parser::new(rest, &no_callees, &[], Scope::Independent, imports);
                    if let Some(mut kernel) = parser.function() {
                        if !namespace.is_empty() {
                            kernel.name = format!("{namespace}\\{}", kernel.name);
                        }
                        kernels.push(kernel);
                        continue;
                    }
                    parser.rejection_reason
                };
                if let Some(report) = &mut skipped {
                    report.push(Skipped {
                        function: name.text.clone(),
                        line: token.line,
                        reason,
                    });
                }
            }
            _ => {}
        }
    }
}

// Scan beyond the prefix without inheriting its local inlining assumptions.
use super::{Kernel, Kind, Parser, Scope, Token};
use std::collections::{BTreeSet, HashMap};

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

fn boundary(prefix: &[Token], modifiers: &[&str], member: bool) -> bool {
    for token in prefix.iter().rev() {
        if !modifiers.iter().any(|m| token.text.eq_ignore_ascii_case(m)) {
            return matches!(token.kind, Kind::Semicolon | Kind::CloseBrace)
                || (member && token.kind == Kind::OpenBrace);
        }
    }
    true
}

// A syntax filter only. The live class entry remains authoritative for
// ownership, type, hooks and layout, including promoted properties.
fn integer_properties(header: &[Token]) -> BTreeSet<&str> {
    let mut fields = BTreeSet::new();
    let mut depth = 0;
    for (i, token) in header.iter().enumerate() {
        match token.kind {
            Kind::OpenBrace => depth += 1,
            Kind::CloseBrace if depth <= 1 => break,
            Kind::CloseBrace => depth -= 1,
            Kind::Variable
                if depth == 1 && i >= 2 && header[i - 1].text.eq_ignore_ascii_case("int") =>
            {
                let mut visible = false;
                for modifier in header[..i - 1].iter().rev() {
                    match modifier.text.to_ascii_lowercase().as_str() {
                        "readonly" | "final" => (),
                        "public" | "protected" | "private" | "var" => visible = true,
                        "static" => {
                            visible = false;
                            break;
                        }
                        _ => break,
                    }
                }
                if visible {
                    fields.insert(&token.text[1..]);
                }
            }
            _ => {}
        }
    }
    fields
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
    let mut class = None;
    let mut fields = BTreeSet::new();
    for (i, token) in tokens.iter().enumerate() {
        let rest = &tokens[i..];
        match token.kind {
            Kind::OpenBrace => braces += 1,
            Kind::CloseBrace if braces > 0 => {
                braces -= 1;
                if braces == 0 {
                    class = None;
                }
            }
            // The first namespace's opening brace was removed with the header.
            Kind::CloseBrace => break,
            Kind::Control if braces == 0 && alternative(&rest[1..]) => controls += 1,
            Kind::EndControl if braces == 0 => {
                let Some(depth) = controls.checked_sub(1) else {
                    break;
                };
                controls = depth;
            }
            Kind::Class
                if braces == 0
                    && controls == 0
                    && boundary(&tokens[..i], &["abstract", "final", "readonly"], false) =>
            {
                // TOKEN_PARSE has validated the header, including extends and
                // implements. Neither anonymous classes nor ::class have names.
                class = rest
                    .get(1)
                    .filter(|t| t.kind == Kind::Name)
                    .map(|t| &t.text);
                if class.is_some() {
                    fields = integer_properties(rest);
                }
            }
            Kind::Function => {
                let Some(name) = declaration(rest) else {
                    continue;
                };
                let member = class.filter(|_| braces == 1);
                let modifiers: &[&str] = if member.is_some() {
                    &["public", "private", "protected", "final", "static"]
                } else {
                    &[]
                };
                let reason = if (braces != 0 && member.is_none()) || controls != 0 {
                    "nested_scope"
                } else if !boundary(&tokens[..i], modifiers, member.is_some()) {
                    "unsupported_context"
                } else {
                    let scope = if member.is_some() {
                        Scope::Method
                    } else {
                        Scope::Independent
                    };
                    let mut parser = Parser::new(rest, &no_callees, &[], scope, imports);
                    if member.is_some()
                        && !tokens[..i]
                            .iter()
                            .rev()
                            .take_while(|t| {
                                modifiers.iter().any(|m| t.text.eq_ignore_ascii_case(m))
                            })
                            .any(|t| t.text.eq_ignore_ascii_case("static"))
                    {
                        parser.properties = Some(&fields);
                    }
                    if let Some(mut kernel) = parser.function() {
                        if let Some(class) = member {
                            kernel.name = format!("{class}::{}", kernel.name);
                        }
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

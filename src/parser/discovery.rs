// Scan beyond the prefix without inheriting its local inlining assumptions.
use super::{Kernel, Kind, Parser, Scope, Token};
use std::collections::{BTreeSet, HashMap};

#[derive(serde::Serialize)]
pub struct Skipped {
    function: String,
    line: usize,
    reason: &'static str,
}

impl Skipped {
    pub fn inline_only(kernel: &Kernel) -> Self {
        Self {
            function: kernel.name.clone(),
            line: kernel.line,
            reason: "inline_only",
        }
    }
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
fn typed_properties<'a>(header: &'a [Token], ty: &str) -> BTreeSet<&'a str> {
    let mut fields = BTreeSet::new();
    let mut depth = 0;
    for (i, token) in header.iter().enumerate() {
        match token.kind {
            Kind::OpenBrace => depth += 1,
            Kind::CloseBrace if depth <= 1 => break,
            Kind::CloseBrace => depth -= 1,
            Kind::Variable
                if depth == 1 && i >= 2 && header[i - 1].text.eq_ignore_ascii_case(ty) =>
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

const MODIFIERS: &[&str] = &["public", "private", "protected", "final", "static"];

fn method_modifiers(prefix: &[Token]) -> impl Iterator<Item = &str> {
    prefix
        .iter()
        .rev()
        .take_while(|t| MODIFIERS.iter().any(|m| t.text.eq_ignore_ascii_case(m)))
        .map(|t| t.text.as_str())
}

fn instance(prefix: &[Token]) -> bool {
    !method_modifiers(prefix).any(|m| m.eq_ignore_ascii_case("static"))
}

// Analyze only referenced declarations in the same lexical class. Each
// round consumes completed summaries from earlier rounds, so declaration
// order is immaterial and cycles have no starting point.
fn method_summaries(
    header: &[Token],
    fields: &BTreeSet<&str>,
    bare_builtins: bool,
    imports: super::Imports,
) -> HashMap<String, Kernel> {
    let mut depth = 0;
    let mut calls = BTreeSet::new();
    let mut candidates = Vec::new();
    for (i, token) in header.iter().enumerate() {
        let rest = &header[i..];
        match token.kind {
            Kind::OpenBrace => depth += 1,
            Kind::CloseBrace if depth <= 1 => break,
            Kind::CloseBrace => depth -= 1,
            Kind::Variable
                if token.text == "$this"
                    && rest.len() >= 4
                    && rest[1].text == "->"
                    && rest[3].kind == Kind::OpenParen =>
            {
                calls.insert(rest[2].text.to_ascii_lowercase());
            }
            Kind::Function
                if depth == 1
                    && boundary(&header[..i], MODIFIERS, true)
                    && instance(&header[..i]) =>
            {
                if let Some(name) = declaration(rest) {
                    candidates.push((name.text.to_ascii_lowercase(), rest));
                }
            }
            _ => {}
        }
    }
    let mut methods = HashMap::new();
    let no_callees = HashMap::new();
    candidates.retain(|(name, _)| calls.contains(name));
    for _ in 0..4 {
        let mut next = Vec::new();
        for (name, rest) in &candidates {
            if methods.contains_key(name) {
                continue;
            }
            let mut parser = Parser::new(rest, &no_callees, &[], Scope::Method, imports);
            parser.bare_builtins = bare_builtins;
            parser.properties = Some(fields);
            parser.methods = Some(&methods);
            if let Some(kernel) = parser.function()
                && let Some(body) = kernel.integer()
                && !body.effects.uses_constant
                && !body.effects.iterates
                && body.array_param.is_none()
                && body.mixed.is_empty()
                && body.nullable.is_empty()
            {
                next.push((name.clone(), kernel));
            }
        }
        if next.is_empty() {
            break;
        }
        methods.extend(next);
    }
    methods
}

// A standalone helper crossing can cost more than a Zend property fetch.
// Keep summaries for inlining even when no native entry point is emitted.
fn inline_only(kernel: &Kernel) -> bool {
    kernel.integer().is_some_and(|body| {
        !body.effects.iterates
            && (matches!(body.steps.as_slice(), [super::Step::Property { .. }])
                || body.effects.inlined_methods == 1)
    })
}

pub(super) fn independent(
    namespace: &str,
    tokens: &[Token],
    kernels: &mut Vec<Kernel>,
    mut skipped: Option<&mut Vec<Skipped>>,
    imports: super::Imports,
) {
    let no_callees = HashMap::new();
    // A class import alone cannot redirect a function call. Reject bare
    // builtins for the whole suffix if it includes any function import,
    // including mixed groups such as use Lib\{Thing, function size as strlen}.
    let mut in_use = false;
    let allow_unqualified = !tokens.iter().any(|token| {
        if token.text.eq_ignore_ascii_case("use") {
            in_use = true;
        } else if token.kind == Kind::Semicolon {
            in_use = false;
        }
        in_use && token.kind == Kind::Function
    });
    let bare_builtins = namespace.is_empty() && allow_unqualified;
    let reductions = std::env::var_os("PHPC_BOUNDED_REDUCTION").as_deref() == Some("1".as_ref());
    let mut braces = 0usize;
    let mut controls = 0usize;
    let mut class = None;
    let mut methods = HashMap::new();
    let mut fields = BTreeSet::new();
    let mut arrays = BTreeSet::new();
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
                class = rest.get(1).filter(|t| t.kind == Kind::Name).map(|t| {
                    if namespace.is_empty() {
                        t.text.clone()
                    } else {
                        format!("{namespace}\\{}", t.text)
                    }
                });
                if class.is_some() {
                    fields = typed_properties(rest, "int");
                    arrays = typed_properties(rest, "array");
                    methods = method_summaries(rest, &fields, bare_builtins, imports);
                }
            }
            Kind::Function | Kind::Arrow
                if rest.get(1).is_some_and(|t| t.kind == Kind::OpenParen) =>
            {
                // A closure has its own locals, even inside a known class.
                let mut parser = Parser::new(rest, &no_callees, &[], Scope::Independent, imports);
                if let Some(kernel) = parser.closure() {
                    kernels.push(kernel);
                }
            }
            Kind::Function => {
                let Some(name) = declaration(rest) else {
                    continue;
                };
                let member = class.as_deref().filter(|_| braces == 1);
                let modifiers: &[&str] = if member.is_some() { MODIFIERS } else { &[] };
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
                    parser.bare_builtins = bare_builtins;
                    parser.allow_unqualified = allow_unqualified;
                    parser.class = member;
                    let is_instance = instance(&tokens[..i]);
                    if member.is_some() && is_instance {
                        parser.methods = Some(&methods);
                        parser.properties = Some(&fields);
                        parser.array_properties = Some(&arrays);
                    }
                    if let Some(mut kernel) = parser.function().or_else(|| {
                        if reductions && member.is_none() {
                            Parser::new(rest, &no_callees, &[], scope, imports).reduction()
                        } else {
                            None
                        }
                    }) {
                        if member.is_some() && inline_only(&kernel) {
                            if let Some(report) = &mut skipped {
                                report.push(Skipped {
                                    function: name.text.clone(),
                                    line: token.line,
                                    reason: "inline_only",
                                });
                            }
                            continue;
                        }
                        if let Some(class) = member {
                            kernel.name = format!("{class}::{}", kernel.name);
                            if let super::Body::Integer(body) = &mut kernel.body {
                                body.public_static = !is_instance
                                    && !method_modifiers(&tokens[..i]).any(|m| {
                                        m.eq_ignore_ascii_case("private")
                                            || m.eq_ignore_ascii_case("protected")
                                    });
                            }
                        } else if !namespace.is_empty() {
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

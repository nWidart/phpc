// PHP validates the grammar. Only complete bodies may be lowered.
mod discovery;
mod json;

pub use discovery::{Skipped, report_skipped};

use crate::ir::{Body, Comparison, IntegerBody, Kernel, Op, RowKind, Step, Value};
use serde::Deserialize;
use std::collections::{BTreeMap, BTreeSet, HashMap};

#[derive(Deserialize, PartialEq)]
enum Kind {
    Variable,
    Integer,
    Name,
    Quoted,
    Text,
    OpenBrace,
    CloseBrace,
    Semicolon,
    Public,
    Function,
    Namespace,
    Declare,
    OpenParen,
    CloseParen,
    Colon,
    Control,
    EndControl,
    Other,
}

#[derive(Deserialize)]
pub struct Token {
    pos: usize,
    line: usize,
    pub text: String,
    kind: Kind,
}

pub fn functions(
    namespace: &str,
    tokens: &[Token],
    mut skipped: Option<&mut Vec<Skipped>>,
) -> Vec<Kernel> {
    // Even a declare(ticks=1) inside an uncalled method can affect later
    // declarations. Cut the stream before any pass skips over that method.
    let boundary = tokens
        .iter()
        .position(|t| matches!(t.kind, Kind::Namespace | Kind::Declare))
        .unwrap_or(tokens.len());
    let (mut tokens, excluded) = tokens.split_at(boundary);
    let mut kernels = Vec::new();
    let mut callees = HashMap::new();
    let scope = if namespace.is_empty() {
        Scope::Global
    } else {
        Scope::Namespaced
    };
    while !tokens.is_empty() {
        let mut parser = Parser::new(tokens, &callees, &kernels, scope);
        let Some(mut kernel) = parser.function() else {
            break;
        };
        tokens = parser.tokens;
        // Calls must be unqualified and refer to an earlier declaration in
        // this namespace. No imports or namespace changes in the prefix.
        if !kernel.has_loop() {
            callees.insert(kernel.name.to_ascii_lowercase(), kernels.len());
        }
        if !namespace.is_empty() {
            kernel.name = format!("{namespace}\\{}", kernel.name);
        }
        kernels.push(kernel);
    }
    let rest = methods(namespace, tokens, &mut kernels);
    discovery::independent(namespace, rest, &mut kernels, skipped.as_deref_mut());
    if let (Some(report), Some(first)) = (skipped, excluded.first()) {
        let reason = if first.kind == Kind::Declare {
            "declare_directive"
        } else {
            "namespace_boundary"
        };
        report_skipped(excluded, reason, report);
    }
    kernels
}

fn methods<'a>(namespace: &str, mut tokens: &'a [Token], kernels: &mut Vec<Kernel>) -> &'a [Token] {
    // Imports are safe to skip here only because methods cannot lower calls.
    // The following independent pass also ignores unqualified calls.
    while tokens.first().is_some_and(|t| t.text == "use") {
        let Some(end) = tokens.iter().position(|t| t.kind == Kind::Semicolon) else {
            return &[];
        };
        tokens = &tokens[end + 1..];
    }
    let no_callees = HashMap::new();
    let prefix = if namespace.is_empty() {
        String::new()
    } else {
        format!("{namespace}\\")
    };
    while let [modifier, class, name, open, rest @ ..] = tokens {
        if modifier.text != "final"
            || class.text != "class"
            || name.kind != Kind::Name
            || open.kind != Kind::OpenBrace
        {
            break;
        }
        let mut depth = 1;
        let mut member_start = true;
        tokens = rest;
        while let Some((token, tail)) = tokens.split_first() {
            tokens = tail;
            if depth == 1 && member_start && token.kind == Kind::Public {
                let mut parser = Parser::new(tail, &no_callees, &[], Scope::Method);
                if let Some(mut kernel) = parser.function() {
                    kernel.name = format!("{prefix}{}::{}", name.text, kernel.name);
                    kernels.push(kernel);
                    tokens = parser.tokens;
                    continue;
                }
            }
            // Skip unsupported members as units, including nested closures,
            // anonymous classes and interpolated strings in their bodies.
            match token.kind {
                Kind::OpenBrace => depth += 1,
                Kind::CloseBrace => {
                    depth -= 1;
                    if depth == 0 {
                        break;
                    }
                }
                _ => {}
            }
            member_start = matches!(token.kind, Kind::Semicolon | Kind::CloseBrace);
        }
    }
    tokens
}

#[derive(Clone, Copy, PartialEq)]
enum Scope {
    Global,
    Namespaced,
    Independent,
    Method,
}

struct Parser<'a, 'scope> {
    tokens: &'a [Token],
    callees: &'scope HashMap<String, usize>,
    kernels: &'scope [Kernel],
    remaining: usize,
    locals: BTreeMap<&'a str, usize>,
    slots: usize,
    arity: usize,
    nullable: BTreeSet<usize>,
    // Params are immutable. Track which can still be null on this path.
    may_null: BTreeSet<usize>,
    exit: Option<usize>,
    scope: Scope,
    rejection_reason: &'static str,
    array_param: Option<usize>,
    row: Option<&'a str>,
    row_kind: Option<RowKind>,
}

impl<'a, 'scope> Parser<'a, 'scope> {
    fn new(
        tokens: &'a [Token],
        callees: &'scope HashMap<String, usize>,
        kernels: &'scope [Kernel],
        scope: Scope,
    ) -> Self {
        Self {
            tokens,
            callees,
            kernels,
            // Bound code growth even for chains of repeated calls.
            remaining: 512,
            locals: BTreeMap::new(),
            slots: 0,
            arity: 0,
            nullable: BTreeSet::new(),
            may_null: BTreeSet::new(),
            exit: None,
            scope,
            rejection_reason: "unsupported_signature",
            array_param: None,
            row: None,
            row_kind: None,
        }
    }

    fn peek(&self) -> Option<&'a str> {
        self.tokens.first().map(|t| t.text.as_str())
    }

    fn take(&mut self) -> Option<&'a Token> {
        let (first, rest) = self.tokens.split_first()?;
        self.tokens = rest;
        Some(first)
    }

    fn expect(&mut self, text: &str) -> Option<()> {
        (self.take()?.text == text).then_some(())
    }

    fn variable(&mut self) -> Option<&'a str> {
        let token = self.take()?;
        if token.kind != Kind::Variable
            || matches!(
                token.text.as_str(),
                "$this"
                    | "$GLOBALS"
                    | "$_SERVER"
                    | "$_GET"
                    | "$_POST"
                    | "$_FILES"
                    | "$_COOKIE"
                    | "$_SESSION"
                    | "$_REQUEST"
                    | "$_ENV"
            )
        {
            return None;
        }
        Some(&token.text)
    }

    fn slot(&mut self) -> usize {
        let slot = self.slots;
        self.slots += 1;
        slot
    }

    fn define(&mut self, name: &'a str) -> Option<usize> {
        let slot = self.slot();
        self.locals.insert(name, slot).is_none().then_some(slot)
    }

    fn function(&mut self) -> Option<Kernel> {
        let line = self.tokens.first()?.line;
        self.expect("function")?;
        let name = self.take()?;
        if name.kind != Kind::Name || (self.scope == Scope::Method && name.text.starts_with("__")) {
            return None;
        }
        self.expect("(")?;
        if self.scope == Scope::Global && self.peek()? == "string" {
            return self.json_function(name.text.clone(), line);
        }
        let mut params = Vec::new();
        loop {
            match self.take()?.text.as_str() {
                "?" => {
                    self.expect("int")?;
                    self.nullable.insert(params.len());
                }
                "int" if self.peek()? == "|" => {
                    self.expect("|")?;
                    self.expect("null")?;
                    self.nullable.insert(params.len());
                }
                "int" => (),
                "array" if self.scope != Scope::Method && self.array_param.is_none() => {
                    self.array_param = Some(params.len())
                }
                _ => return None,
            }
            let param = self.variable()?;
            self.define(param)?;
            params.push(param.to_owned());
            if self.peek()? == ")" {
                break;
            }
            if params.len() == 4 {
                return None;
            }
            self.expect(",")?;
        }
        self.arity = params.len();
        self.may_null.clone_from(&self.nullable);
        self.expect(")")?;
        self.expect(":")?;
        self.expect("int")?;
        self.expect("{")?;
        self.rejection_reason = "unsupported_body";
        let start = self.tokens.first()?.pos;
        let mut steps = Vec::new();
        let mut loop_seen = false;
        let mut terminal = false;
        while !terminal && self.peek()? != "return" {
            match self.peek()? {
                "for" if !loop_seen && self.array_param.is_none() => {
                    self.remaining = self.remaining.checked_sub(1)?;
                    steps.push(self.counted_loop()?);
                    loop_seen = true;
                }
                "foreach" if !loop_seen => {
                    self.remaining = self.remaining.checked_sub(1)?;
                    steps.push(self.foreach()?);
                    loop_seen = true;
                }
                _ => terminal = self.statement(&mut steps, None, 0)?,
            }
        }
        if self.array_param.is_some() && !loop_seen {
            return None;
        }
        let mut leaf_range = None;
        let (result, end) = if terminal {
            (Value::Slot(self.exit?), self.tokens.first()?.pos)
        } else {
            self.expect("return")?;
            let expression = self.tokens;
            let result = self.expression(&mut steps, 0, 0)?;
            let last = &expression[expression.len() - self.tokens.len() - 1];
            let end = self.take()?;
            if end.text != ";" || steps.is_empty() {
                return None;
            }
            leaf_range = Some(expression[0].pos..last.pos + last.text.len());
            (result, end.pos + 1)
        };
        self.expect("}")?;
        let result = if let Some(dest) = self.exit {
            if !terminal {
                steps.push(Step::Set {
                    dest,
                    value: result,
                });
            }
            steps.push(Step::Join { dest });
            Value::Slot(dest)
        } else {
            result
        };
        let mut kernel = Kernel {
            name: name.text.clone(),
            line,
            params,
            body: Body::Integer(IntegerBody {
                nullable: self.nullable.clone(),
                array_param: self.array_param,
                slots: self.slots,
                steps,
                result,
            }),
            on_overflow: start..end,
        };
        if kernel.leaf().is_some() {
            kernel.on_overflow = leaf_range?;
        }
        Some(kernel)
    }

    fn counted_loop(&mut self) -> Option<Step> {
        self.expect("for")?;
        self.expect("(")?;
        let var = self.variable()?;
        let index = self.define(var)?;
        self.expect("=")?;
        let start = match self.take()?.text.as_str() {
            "0" => 0,
            "1" => 1,
            _ => return None,
        };
        self.expect(";")?;
        if self.variable()? != var {
            return None;
        }
        let inclusive = match self.take()?.text.as_str() {
            "<" => false,
            "<=" => true,
            _ => return None,
        };
        let bound = self.variable()?;
        let limit = *self.locals.get(bound)?;
        if limit >= self.arity || self.may_null.contains(&limit) {
            return None;
        }
        self.expect(";")?;
        if self.peek()? == "++" {
            self.expect("++")?;
            self.expect(var)?;
        } else {
            self.expect(var)?;
            self.expect("++")?;
        }
        self.expect(")")?;
        let body = self.loop_block(Some(index))?;
        if body.is_empty() {
            return None;
        }
        // The loop can run zero times. Its initializer always defines the
        // counter, but a temporary created in the body may not exist on exit.
        self.locals.retain(|_, slot| *slot <= index);
        Some(Step::Loop {
            index,
            start,
            limit,
            inclusive,
            body,
        })
    }

    fn foreach(&mut self) -> Option<Step> {
        self.expect("foreach")?;
        self.expect("(")?;
        let name = self.variable()?;
        let array = *self.locals.get(name)?;
        if Some(array) != self.array_param {
            return None;
        }
        self.expect("as")?;
        let row = self.variable()?;
        if self.locals.contains_key(row) {
            return None;
        }
        self.expect(")")?;
        self.row = Some(row);
        let before = self.slots;
        let body = self.loop_block(None)?;
        self.row = None;
        self.locals.retain(|_, slot| *slot < before);
        if body.is_empty() {
            return None;
        }
        Some(Step::Each {
            array,
            kind: self.row_kind.unwrap_or(RowKind::Array),
            body,
        })
    }

    fn loop_block(&mut self, index: Option<usize>) -> Option<Vec<Step>> {
        // A loop may execute zero times. No refinement in its body survives.
        let before = self.may_null.clone();
        let (body, _) = self.block(index, 0)?;
        self.may_null = before;
        Some(body)
    }

    fn block(&mut self, index: Option<usize>, depth: u8) -> Option<(Vec<Step>, bool)> {
        self.expect("{")?;
        let mut steps = Vec::new();
        let mut terminal = false;
        while !terminal && self.peek()? != "}" {
            terminal = self.statement(&mut steps, index, depth)?;
        }
        self.expect("}")?;
        Some((steps, terminal))
    }

    // True means there is no edge from this statement to the next statement.
    fn statement(
        &mut self,
        steps: &mut Vec<Step>,
        index: Option<usize>,
        depth: u8,
    ) -> Option<bool> {
        if self.peek()? == "return" {
            self.expect("return")?;
            let value = self.expression(steps, 0, 0)?;
            self.expect(";")?;
            self.remaining = self.remaining.checked_sub(1)?;
            let dest = self.exit.unwrap_or_else(|| self.slot());
            self.exit = Some(dest);
            steps.push(Step::Exit { dest, value });
            return Some(true);
        }
        if self.peek()? != "if" {
            self.assignment(steps, index)?;
            return Some(false);
        }
        if depth >= 32 {
            return None;
        }
        self.remaining = self.remaining.checked_sub(1)?;
        self.expect("if")?;
        self.expect("(")?;
        // PHP comparisons bind more tightly than bitwise &. Parenthesized
        // masks are fine, but an ungrouped mask is not an integer comparison.
        let test = match self.tokens {
            [var, op, null, close, ..]
                if var.kind == Kind::Variable
                    && matches!(op.text.as_str(), "===" | "!==")
                    // A preceding "use const ... as null" can redirect the bare name.
                    && (null.text == r"\null" || (null.text == "null"
                        && matches!(self.scope, Scope::Global | Scope::Namespaced)))
                    && close.kind == Kind::CloseParen =>
            {
                let slot = *self.locals.get(var.text.as_str())?;
                if !self.nullable.contains(&slot) {
                    return None;
                }
                Some(slot)
            }
            _ => None,
        };
        let left = if let Some(slot) = test {
            self.take()?;
            Value::IsNull(slot)
        } else {
            self.expression(steps, 2, 0)?
        };
        let comparison = match self.take()?.text.as_str() {
            "<" => Comparison::Less,
            "<=" => Comparison::LessEqual,
            ">" => Comparison::Greater,
            ">=" => Comparison::GreaterEqual,
            "===" => Comparison::Equal,
            "!==" => Comparison::NotEqual,
            _ => return None,
        };
        let right = if test.is_some() {
            self.expect("null")?;
            Value::Literal(1)
        } else {
            self.expression(steps, 2, 0)?
        };
        self.expect(")")?;

        let incoming = self.locals.clone();
        let before = self.may_null.clone();
        if let Some(slot) = test
            && matches!(comparison, Comparison::NotEqual)
        {
            self.may_null.remove(&slot);
        }
        let (yes, yes_exits) = self.block(index, depth + 1)?;
        let yes_locals = std::mem::replace(&mut self.locals, incoming);
        let yes_nulls = std::mem::replace(&mut self.may_null, before);
        if let Some(slot) = test
            && matches!(comparison, Comparison::Equal)
        {
            self.may_null.remove(&slot);
        }
        let (mut no, no_exits) = if self.peek()? == "else" {
            self.expect("else")?;
            self.block(index, depth + 1)?
        } else {
            (Vec::new(), false)
        };

        // Merge only reachable predecessors. New locals need a definition
        // on every incoming edge. Nullability survives if any edge allows it.
        if !yes_exits && no_exits {
            self.locals = yes_locals;
            self.may_null = yes_nulls;
        } else if !yes_exits {
            self.may_null.extend(yes_nulls);
            self.locals.retain(|name, _| yes_locals.contains_key(name));
            for (name, slot) in &mut self.locals {
                let dest = yes_locals[name];
                if dest != *slot {
                    self.remaining = self.remaining.checked_sub(1)?;
                    no.push(Step::Set {
                        dest,
                        value: Value::Slot(*slot),
                    });
                    *slot = dest;
                }
            }
        }
        steps.push(Step::Branch {
            comparison,
            args: [left, right],
            yes,
            no,
        });
        Some(yes_exits && no_exits)
    }

    fn read_variable(&mut self, steps: &mut Vec<Step>) -> Option<Value> {
        let name = self.variable()?;
        if Some(name) != self.row {
            let slot = *self.locals.get(name)?;
            return (Some(slot) != self.array_param && !self.may_null.contains(&slot))
                .then_some(Value::Slot(slot));
        }
        let (kind, key) = match self.peek()? {
            "[" => {
                self.take()?;
                let literal = &self.take()?.text;
                self.expect("]")?;
                (
                    RowKind::Array,
                    literal.strip_prefix('\'')?.strip_suffix('\'')?,
                )
            }
            "->" => {
                self.take()?;
                let property = self.take()?;
                if property.kind != Kind::Name {
                    return None;
                }
                (RowKind::StdClass, property.text.as_str())
            }
            _ => {
                // A bare read leaves the next operator or delimiter untouched.
                // Keep the iteration value out of the writable locals map.
                let slot = match self.row_kind {
                    Some(RowKind::Integer { slot }) => slot,
                    Some(_) => return None,
                    None => self.slot(),
                };
                self.row_kind = Some(RowKind::Integer { slot });
                return Some(Value::Slot(slot));
            }
        };
        // One representation per loop. An array offset and an object property
        // with the same spelling need not read the same value.
        if self.row_kind.is_some_and(|previous| previous != kind) {
            return None;
        }
        self.row_kind = Some(kind);
        // Never reinterpret PHP string escapes or numeric string keys.
        if key.is_empty()
            || key.as_bytes()[0].is_ascii_digit()
            || !key.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
        {
            return None;
        }
        self.remaining = self.remaining.checked_sub(1)?;
        let dest = self.slot();
        steps.push(Step::Field {
            dest,
            key: key.to_owned(),
        });
        Some(Value::Slot(dest))
    }

    fn assignment(&mut self, steps: &mut Vec<Step>, index: Option<usize>) -> Option<()> {
        let name = self.variable()?;
        if self.row == Some(name) {
            return None;
        }
        let existing = self.locals.get(name).copied();
        let op = match self.take()?.text.as_str() {
            "=" => None,
            "+=" => Some(Op::Add),
            "-=" => Some(Op::Sub),
            "*=" => Some(Op::Mul),
            _ => return None,
        };
        // Resolve the RHS before defining a new local.
        let mut value = self.expression(steps, 0, 0)?;
        self.expect(";")?;
        let dest = match existing {
            Some(slot) if slot >= self.arity && Some(slot) != index => slot,
            None if op.is_none() => self.define(name)?,
            _ => return None,
        };
        if let Some(op) = op {
            value = self.binary(steps, op, [Value::Slot(dest), value])?;
        }
        self.remaining = self.remaining.checked_sub(1)?;
        steps.push(Step::Set { dest, value });
        Some(())
    }

    fn binary(&mut self, steps: &mut Vec<Step>, op: Op, args: [Value; 2]) -> Option<Value> {
        self.remaining = self.remaining.checked_sub(1)?;
        let dest = self.slot();
        steps.push(Step::Binary { dest, op, args });
        Some(Value::Slot(dest))
    }

    fn call(&mut self, steps: &mut Vec<Step>, depth: u8) -> Option<Value> {
        if self.scope == Scope::Method {
            return None;
        }
        let name = self.take()?.text.to_ascii_lowercase();
        if name == "\\intdiv" || (self.scope == Scope::Global && name == "intdiv") {
            self.expect("(")?;
            let dividend = self.expression(steps, 0, depth + 1)?;
            self.expect(",")?;
            let divisor = self.expression(steps, 0, depth + 1)?;
            self.expect(")")?;
            return self.binary(steps, Op::IntDiv, [dividend, divisor]);
        }
        let Some(&index) = self.callees.get(&name) else {
            self.rejection_reason = "unresolved_call";
            return None;
        };
        let callee = &self.kernels[index];
        self.expect("(")?;
        let mut args = Vec::new();
        for i in 0..callee.params.len() {
            if i != 0 {
                self.expect(",")?;
            }
            args.push(self.expression(steps, 0, depth + 1)?);
        }
        self.expect(")")?;

        // Parameters are read-only. Substitute the already evaluated values
        // and give all callee locals and intermediate results fresh slots.
        let callee = callee.integer()?;
        if !callee.nullable.is_empty() {
            return None;
        }
        let mut inline = Inline {
            args: &args,
            offset: self.slots,
            remaining: &mut self.remaining,
        };
        self.slots += callee.slots - args.len();
        inline.copy(&callee.steps, steps, 0)?;
        Some(inline.remap(callee.result))
    }

    // Precedence climbing, with left-associative PHP operators. Flat steps
    // preserve intermediate overflow checks even for unused call arguments.
    fn expression(&mut self, steps: &mut Vec<Step>, min: u8, depth: u8) -> Option<Value> {
        if depth >= 64 {
            return None;
        }
        let token = self.tokens.first()?;
        let mut lhs = match token.kind {
            Kind::Variable => self.read_variable(steps)?,
            Kind::Integer => {
                let digits = &self.take()?.text;
                if digits.len() > 1 && digits.starts_with('0') {
                    return None;
                }
                Value::Literal(digits.parse().ok()?)
            }
            Kind::Name => self.call(steps, depth)?,
            Kind::Other if token.text.eq_ignore_ascii_case("\\intdiv") => {
                self.call(steps, depth)?
            }
            Kind::Other if token.text == "-" => {
                self.expect("-")?;
                let operand = self.expression(steps, 4, depth + 1)?;
                self.binary(steps, Op::Sub, [Value::Literal(0), operand])?
            }
            Kind::OpenParen => {
                self.expect("(")?;
                let inner = self.expression(steps, 0, depth + 1)?;
                self.expect(")")?;
                inner
            }
            _ => return None,
        };
        loop {
            let (prec, op) = match self.peek()? {
                "&" => (1, Op::And),
                "+" => (2, Op::Add),
                "-" => (2, Op::Sub),
                "*" => (3, Op::Mul),
                _ => break,
            };
            if prec < min {
                break;
            }
            self.take()?;
            let rhs = self.expression(steps, prec + 1, depth + 1)?;
            lhs = self.binary(steps, op, [lhs, rhs])?;
        }
        Some(lhs)
    }
}

// Map the entire control-flow tree. Counting nested instructions prevents
// chains of calls from escaping the expansion budget.
struct Inline<'a> {
    args: &'a [Value],
    offset: usize,
    remaining: &'a mut usize,
}

impl Inline<'_> {
    fn local(&self, slot: usize) -> usize {
        self.offset + (slot - self.args.len())
    }

    fn remap(&self, value: Value) -> Value {
        match value {
            Value::Slot(i) if i < self.args.len() => self.args[i],
            Value::Slot(i) => Value::Slot(self.local(i)),
            literal => literal,
        }
    }

    fn copy(&mut self, source: &[Step], out: &mut Vec<Step>, depth: u8) -> Option<()> {
        if depth > 32 {
            return None;
        }
        *self.remaining = self.remaining.checked_sub(source.len())?;
        for step in source {
            out.push(match *step {
                Step::Exit { dest, value } => Step::Exit {
                    dest: self.local(dest),
                    value: self.remap(value),
                },
                Step::Join { dest } => Step::Join {
                    dest: self.local(dest),
                },
                Step::Binary { dest, op, args } => Step::Binary {
                    dest: self.local(dest),
                    op,
                    args: args.map(|v| self.remap(v)),
                },
                Step::Set { dest, value } => Step::Set {
                    dest: self.local(dest),
                    value: self.remap(value),
                },
                Step::Branch {
                    comparison,
                    args,
                    ref yes,
                    ref no,
                } => {
                    let mut a = Vec::new();
                    let mut b = Vec::new();
                    self.copy(yes, &mut a, depth + 1)?;
                    self.copy(no, &mut b, depth + 1)?;
                    Step::Branch {
                        comparison,
                        args: args.map(|v| self.remap(v)),
                        yes: a,
                        no: b,
                    }
                }
                Step::Loop { .. } | Step::Each { .. } | Step::Field { .. } => return None,
            });
        }
        Some(())
    }
}

// PHP validates the grammar. Each lowering must recognize the complete body.
mod constants;
mod discovery;
mod json;
mod reduction;
mod scalars;
mod tables;

pub use discovery::{Skipped, report_skipped};

use crate::ir::{
    ArrayKey, Body, Closure, Comparison, Effects, IntegerBody, Kernel, Op, RegionResult, RowKind,
    Step, StringOp, Text, Value,
};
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
    Class,
    Function,
    Arrow,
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

// A round can only use summaries proven in earlier rounds. Recursive
// components with no complete body never acquire a summary. Freeze each
// target once published so new duplicates cannot change its expansion.
#[derive(Default)]
pub struct Exports(HashMap<String, Option<(usize, Kernel)>>);

impl Exports {
    pub fn resolve<'a>(units: impl Iterator<Item = &'a crate::frontend::Unit> + Clone) -> Self {
        // Eight cross-file edges, independent of the order of the modules.
        // Final lowering consumes the last round, including non-exportable callers.
        let mut exports = Self::default();
        for _ in 0..8 {
            let mut pending = HashMap::new();
            for (file, unit) in units.clone().enumerate() {
                for kernel in unit.analyze(exports.imports(file), false).kernels {
                    // Source positions identify bodies for diagnostics only.
                    if kernel.integer().is_some_and(|body| body.closure.is_some()) {
                        continue;
                    }
                    let name = kernel.name.to_ascii_lowercase();
                    if exports.0.contains_key(&name) {
                        continue;
                    }
                    let eligible = kernel.integer().is_some_and(|b| {
                        b.effects.can_inline()
                            && (!name.contains("::")
                                || (b.public_static && b.mixed.is_empty() && b.nullable.is_empty()))
                    });
                    pending
                        .entry(name)
                        .and_modify(|slot| *slot = None)
                        .or_insert(eligible.then_some((file, kernel)));
                }
            }
            if !pending.values().any(Option::is_some) {
                break;
            }
            exports.0.extend(pending);
        }
        exports
    }

    pub fn imports(&self, file: usize) -> Imports<'_> {
        Imports {
            file,
            exports: Some(self),
        }
    }
}

#[derive(Clone, Copy, Default)]
pub struct Imports<'a> {
    file: usize,
    exports: Option<&'a Exports>,
}

impl<'a> Imports<'a> {
    // Only explicit static calls can use a same-file export. Free functions
    // retain the initial declaration prefix rules.
    fn static_method(self, name: &str) -> Option<(&'a Kernel, bool)> {
        let (file, target) = self.exports?.0.get(name)?.as_ref()?;
        Some((target, *file != self.file))
    }

    fn lookup(self, name: &str) -> Option<&'a Kernel> {
        let (file, target) = self.exports?.0.get(name)?.as_ref()?;
        (*file != self.file).then_some(target)
    }
}

pub fn functions(
    namespace: &str,
    tokens: &[Token],
    mut skipped: Option<&mut Vec<Skipped>>,
    imports: Imports,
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
        let mut parser = Parser::new(tokens, &callees, &kernels, scope, imports);
        let Some(mut kernel) = parser.function() else {
            break;
        };
        tokens = parser.tokens;
        // Earlier definitions in the prefix also permit local inlining.
        if !kernel.has_loop() {
            callees.insert(kernel.name.to_ascii_lowercase(), kernels.len());
        }
        if !namespace.is_empty() {
            kernel.name = format!("{namespace}\\{}", kernel.name);
        }
        kernels.push(kernel);
    }
    discovery::independent(
        namespace,
        tokens,
        &mut kernels,
        skipped.as_deref_mut(),
        imports,
    );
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
    imports: Imports<'scope>,
    effects: Effects,
    remaining: usize,
    class: Option<&'scope str>,
    bare_builtins: bool,
    allow_unqualified: bool,
    static_calls_allowed: bool,
    methods: Option<&'scope HashMap<String, Kernel>>,
    properties: Option<&'scope BTreeSet<&'a str>>,
    array_properties: Option<&'scope BTreeSet<&'a str>>,
    tables: BTreeSet<usize>,
    previous: Option<(&'a str, usize)>,
    used_previous: bool,
    locals: BTreeMap<&'a str, usize>,
    slots: usize,
    arity: usize,
    nullable: BTreeSet<usize>,
    strings: BTreeSet<usize>,
    mixed: BTreeSet<usize>,
    tested: BTreeSet<usize>,
    // Params are immutable. Track which can still be non-integers on this path.
    unproven: BTreeSet<usize>,
    exit: Option<usize>,
    scope: Scope,
    rejection_reason: &'static str,
    array_param: Option<usize>,
    // A fresh output is never a scalar local or readable by an expression.
    output: Option<&'a str>,
    wrote_output: bool,
    // Keys may only flow directly from a foreach binding into an output key.
    row_key: Option<&'a str>,
    row_slot: Option<usize>,
    row: Option<&'a str>,
    row_kind: Option<RowKind>,
}

impl<'a, 'scope> Parser<'a, 'scope> {
    fn new(
        tokens: &'a [Token],
        callees: &'scope HashMap<String, usize>,
        kernels: &'scope [Kernel],
        scope: Scope,
        imports: Imports<'scope>,
    ) -> Self {
        Self {
            tokens,
            callees,
            kernels,
            imports,
            effects: Effects::default(),
            // Bound code growth even for chains of repeated calls.
            remaining: 512,
            class: None,
            bare_builtins: scope == Scope::Global,
            allow_unqualified: matches!(scope, Scope::Global | Scope::Namespaced),
            static_calls_allowed: false,
            methods: None,
            properties: None,
            array_properties: None,
            tables: BTreeSet::new(),
            previous: None,
            used_previous: false,
            locals: BTreeMap::new(),
            slots: 0,
            arity: 0,
            nullable: BTreeSet::new(),
            strings: BTreeSet::new(),
            mixed: BTreeSet::new(),
            tested: BTreeSet::new(),
            unproven: BTreeSet::new(),
            exit: None,
            scope,
            rejection_reason: "unsupported_signature",
            array_param: None,
            output: None,
            wrote_output: false,
            row_key: None,
            row_slot: None,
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

    fn sequence(&mut self, tokens: &[&str]) -> Option<()> {
        for token in tokens {
            self.expect(token)?;
        }
        Some(())
    }

    fn variable(&mut self) -> Option<&'a str> {
        let token = self.take()?;
        if token.kind != Kind::Variable
            || self.output == Some(token.text.as_str())
            || self.row_key == Some(token.text.as_str())
            || self.previous.is_some_and(|(name, _)| name == token.text)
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

    // Reserve implicit inputs in first-read order before allocating temporaries.
    // The expression parser below must still consume the entire arrow body.
    fn arrow_captures(&mut self, params: &mut Vec<String>) -> Option<()> {
        let expression = self.tokens;
        let mut depth = 0usize;
        for _ in 0..2048 {
            match self.peek()? {
                ";" | "," | ")" | "]" if depth == 0 => {
                    self.tokens = expression;
                    return Some(());
                }
                "(" => depth += 1,
                ")" => depth -= 1,
                "[" | "]" | "{" | "}" | "=>" | ";" => return None,
                _ if self.tokens[0].kind == Kind::Variable => {
                    let name = self.variable()?;
                    if !self.locals.contains_key(name) {
                        if params.len() == 8 {
                            return None;
                        }
                        self.define(name)?;
                        params.push(name.to_owned());
                    }
                    continue;
                }
                _ => {}
            }
            self.take()?;
        }
        None
    }

    fn closure(&mut self) -> Option<Kernel> {
        let keyword = self.take()?;
        let arrow = keyword.kind == Kind::Arrow;
        let name = format!("{{closure}}@{}:{}", keyword.line, keyword.pos);
        self.expect("(")?;
        let mut params = Vec::new();
        while self.peek()? != ")" {
            if params.len() == 4 {
                return None;
            }
            match self.take()?.text.as_str() {
                "int" => (),
                "string" => {
                    self.strings.insert(params.len());
                }
                _ => return None,
            }
            let param = self.variable()?;
            self.define(param)?;
            params.push(param.to_owned());
            if self.peek()? != ")" {
                self.expect(",")?;
            }
        }
        self.expect(")")?;
        let formal = params.len();
        if !arrow && self.peek()? == "use" {
            self.take()?;
            self.expect("(")?;
            while self.peek()? != ")" {
                if params.len() == 8 {
                    return None;
                }
                let capture = self.variable()?;
                self.define(capture)?;
                params.push(capture.to_owned());
                if self.peek()? != ")" {
                    self.expect(",")?;
                }
            }
            self.expect(")")?;
        }
        self.expect(":")?;
        self.effects.returns_bool = match self.take()?.text.as_str() {
            "int" => false,
            "bool" => true,
            _ => return None,
        };
        if arrow {
            self.expect("=>")?;
            self.arrow_captures(&mut params)?;
        } else {
            self.expect("{")?;
        }
        let captures = params.len() - formal;
        self.integer_body(
            name,
            keyword.line,
            params,
            Some(Closure { arrow, captures }),
            false,
        )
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
            // Try the specialized decoder on a fresh cursor. A miss must
            // leave the tokens and local slots intact for byte operations.
            let mut decoder = Self::new(
                self.tokens,
                self.callees,
                self.kernels,
                self.scope,
                self.imports,
            );
            if let Some(kernel) = decoder.json_function(name.text.clone(), line) {
                self.tokens = decoder.tokens;
                return Some(kernel);
            }
        }
        let mut params = Vec::new();
        loop {
            if params.is_empty() && self.properties.is_some() && self.peek()? == ")" {
                break;
            }
            let kind = if self.tokens.first()?.kind == Kind::Variable {
                "mixed"
            } else {
                self.take()?.text.as_str()
            };
            match kind {
                "mixed" => {
                    self.mixed.insert(params.len());
                }
                "?" => {
                    self.expect("int")?;
                    self.nullable.insert(params.len());
                }
                "int" | "string" if self.peek()? == "|" => {
                    self.expect("|")?;
                    match (kind, self.take()?.text.as_str()) {
                        ("int", "null") => {
                            self.nullable.insert(params.len());
                        }
                        ("int", "string") | ("string", "int") if self.scope != Scope::Method => {
                            // Zend validates the union. As with mixed, only an
                            // explicit is_int edge proves the slot is an integer.
                            self.mixed.insert(params.len());
                        }
                        _ => return None,
                    }
                }
                "int" => (),
                "string" => {
                    self.strings.insert(params.len());
                }
                "array" if self.array_param.is_none() => self.array_param = Some(params.len()),
                "iterable" if self.array_param.is_none() => {
                    self.array_param = Some(params.len());
                    self.mixed.insert(params.len());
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
        self.unproven.clone_from(&self.nullable);
        self.unproven.extend(&self.mixed);
        self.expect(")")?;
        self.expect(":")?;
        let array = match self.take()?.text.as_str() {
            "bool" => {
                self.effects.returns_bool = true;
                false
            }
            "int" => false,
            "array" => true,
            _ => return None,
        };
        self.expect("{")?;
        self.integer_body(name.text.clone(), line, params, None, array)
    }

    fn integer_body(
        &mut self,
        name: String,
        line: usize,
        params: Vec<String>,
        closure: Option<Closure>,
        array: bool,
    ) -> Option<Kernel> {
        self.arity = params.len();
        let arrow = closure.is_some_and(|c| c.arrow);
        self.rejection_reason = "unsupported_body";
        let start = self.tokens.first()?.pos;
        let mut steps = Vec::new();
        if array {
            let output = self.variable()?;
            if self.locals.contains_key(output) {
                return None;
            }
            self.sequence(&["=", "[", "]", ";"])?;
            self.output = Some(output);
        }
        let mut loop_seen = false;
        let mut terminal = false;
        while !arrow && !terminal && self.peek()? != "return" {
            match self.peek()? {
                "for" if !loop_seen || array => {
                    self.effects.complex_loop |= loop_seen;
                    self.remaining = self.remaining.checked_sub(1)?;
                    let counted = self.counted_loop(&mut steps)?;
                    steps.push(counted);
                    loop_seen = true;
                }
                "foreach" if array || (!loop_seen && self.scope != Scope::Method) => {
                    self.effects.complex_loop |= loop_seen;
                    self.effects.reads_rows = true;
                    self.remaining = self.remaining.checked_sub(1)?;
                    let each = self.foreach(&mut steps)?;
                    steps.push(each);
                    loop_seen = true;
                }
                _ if array
                    && loop_seen
                    && self.tokens.get(1..5).is_some_and(|t| {
                        t.iter().map(|t| t.text.as_str()).eq(["=", "[", "]", ";"])
                    }) =>
                {
                    self.next_table(&mut steps)?;
                }
                _ => terminal = self.statement(&mut steps, None, 0)?,
            }
        }
        // An iterable that did not feed an array builder cannot be lowered.
        if self.mixed != self.tested
            || self.previous.is_some() != self.used_previous
            || (self.effects.complex_loop && self.effects.inlined_static_calls != 0)
        {
            return None;
        }
        let mut leaf_range = None;
        let (result, end) = if let Some(output) = self.output {
            if !loop_seen || !self.wrote_output || self.exit.is_some() {
                return None;
            }
            self.sequence(&["return", output, ";"])?;
            (RegionResult::Array, self.tokens.first()?.pos)
        } else if terminal {
            (
                RegionResult::Integer(Value::Slot(self.exit?)),
                self.tokens.first()?.pos,
            )
        } else {
            if !arrow {
                self.expect("return")?;
            }
            let expression = self.tokens;
            let result = self.return_value(&mut steps)?;
            let last = &expression[expression.len() - self.tokens.len() - 1];
            if steps.is_empty() {
                return None;
            }
            let end = last.pos + last.text.len();
            leaf_range = Some(expression[0].pos..end);
            if arrow {
                if !matches!(self.peek()?, ";" | "," | ")" | "]") {
                    return None;
                }
                (RegionResult::Integer(result), end)
            } else {
                let semi = self.take()?;
                if semi.kind != Kind::Semicolon {
                    return None;
                }
                (RegionResult::Integer(result), semi.pos + 1)
            }
        };
        if !arrow {
            self.expect("}")?;
        }
        let result = if let Some(dest) = self.exit {
            // Reserve the shared join and, for a fallthrough, its result copy.
            self.remaining.checked_sub(if terminal { 1 } else { 2 })?;
            if !terminal {
                let RegionResult::Integer(value) = result else {
                    return None;
                };
                steps.push(Step::Set { dest, value });
            }
            steps.push(Step::Join { dest });
            RegionResult::Integer(Value::Slot(dest))
        } else {
            result
        };
        if self.arity == 0 && !self.effects.reads_properties {
            return None;
        }
        self.effects.requires_is_int |= self.mixed.iter().any(|&p| Some(p) != self.array_param);
        self.effects.iterates = loop_seen;
        if self.array_param.is_some() && !self.effects.reads_rows && !self.effects.reads_keys {
            return None;
        }
        let mut kernel = Kernel {
            name,
            line,
            params,
            body: Body::Integer(Box::new(IntegerBody {
                closure,
                reduction_index: None,
                public_static: false,
                effects: std::mem::take(&mut self.effects),
                strings: self.strings.clone(),
                mixed: self.mixed.clone(),
                nullable: self.nullable.clone(),
                array_param: self.array_param,
                tables: std::mem::take(&mut self.tables),
                slots: self.slots,
                steps,
                result,
            })),
            on_overflow: start..end,
        };
        if kernel.leaf().is_some() {
            kernel.on_overflow = leaf_range?;
        }
        Some(kernel)
    }

    fn counted_loop(&mut self, steps: &mut Vec<Step>) -> Option<Step> {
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
        let limit = if self.output.is_some() && self.tokens.first()?.kind == Kind::Integer {
            let n = self.decimal()?;
            self.remaining = self.remaining.checked_sub(1)?;
            let dest = self.slot();
            steps.push(Step::Set {
                dest,
                value: Value::Literal(n),
            });
            dest
        } else if self.tokens.first()?.kind == Kind::Variable {
            let bound = self.variable()?;
            let slot = *self.locals.get(bound)?;
            if slot == index
                || Some(slot) == self.array_param
                || self.strings.contains(&slot)
                || self.unproven.contains(&slot)
            {
                return None;
            }
            slot
        } else {
            // strlen of an immutable parameter is invariant. Never hoist
            // arbitrary calls or expressions out of the loop condition.
            let name = self.take()?.text.to_ascii_lowercase();
            if !self.is_string_builtin(&name, "strlen") {
                return None;
            }
            self.string_read(steps, false, 0)?
        };
        self.expect(";")?;
        if self.peek()? == "++" {
            self.expect("++")?;
            self.expect(var)?;
        } else {
            self.expect(var)?;
            self.expect("++")?;
        }
        self.expect(")")?;
        // Static callers compare this parameter at wrapper entry, before
        // any type refinements in the PHP body. Never compare a mixed value.
        self.static_calls_allowed =
            limit < self.arity && !self.mixed.contains(&limit) && !self.nullable.contains(&limit);
        let body = self.loop_block(Some(index))?;
        self.static_calls_allowed = false;
        if body.is_empty() || body.iter().any(|s| s.writes_to(limit)) {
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

    fn foreach(&mut self, steps: &mut Vec<Step>) -> Option<Step> {
        self.sequence(&["foreach", "("])?;
        let array = self.iteration_source(steps)?;
        self.expect("as")?;
        let mut row = self.variable()?;
        if self.peek()? == "=>" {
            if self.output.is_none() || self.locals.contains_key(row) {
                return None;
            }
            self.take()?;
            self.row_key = Some(row);
            row = self.variable()?;
        }
        if self.locals.contains_key(row) {
            return None;
        }
        self.expect(")")?;
        self.row = Some(row);
        let before = self.slots;
        if self.output.is_some() {
            // Reserve before entering any branch. A nested type test cannot
            // make a row look proven on the other side of a join.
            let slot = self.slot();
            self.row_slot = Some(slot);
            self.unproven.insert(slot);
        }
        let body = self.loop_block(None)?;
        self.row = None;
        if let Some(slot) = self.row_slot.take() {
            self.unproven.remove(&slot);
        }
        self.locals.retain(|_, slot| *slot < before);
        if body.is_empty() {
            return None;
        }
        Some(Step::Each {
            array,
            keyed: self.row_key.take().is_some(),
            kind: self.row_kind.take().unwrap_or(RowKind::Array),
            body,
        })
    }

    fn loop_block(&mut self, index: Option<usize>) -> Option<Vec<Step>> {
        // A loop may execute zero times. No refinement in its body survives.
        let before = self.unproven.clone();
        let (body, _) = self.block(index, 0)?;
        self.unproven = before;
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

    // Return the parameter slot and whether the true edge is non-integer.
    // Do not consume any tokens on a miss. Imports can redirect bare names.
    fn type_test(&mut self) -> Option<(usize, bool)> {
        if let [var, op, null, rest @ ..] = self.tokens
            && var.kind == Kind::Variable
            && matches!(op.text.as_str(), "===" | "!==")
            && (null.text == r"\null"
                || (null.text == "null" && matches!(self.scope, Scope::Global | Scope::Namespaced)))
        {
            let slot = *self.locals.get(var.text.as_str())?;
            if !self.nullable.contains(&slot) {
                return None;
            }
            self.tokens = rest;
            return Some((slot, op.text == "==="));
        }
        let negative = self.peek()? == "!";
        let [name, open, var, close, rest @ ..] = &self.tokens[usize::from(negative)..] else {
            return None;
        };
        let row = Some(var.text.as_str()) == self.row && self.row_slot.is_some();
        let bare = if row {
            self.bare_builtins
        } else {
            self.scope == Scope::Global
        };
        if !(name.text == r"\is_int" || (name.text == "is_int" && bare))
            || open.kind != Kind::OpenParen
            || var.kind != Kind::Variable
            || close.kind != Kind::CloseParen
        {
            return None;
        }
        if row {
            let slot = self.row_slot?;
            let kind = RowKind::Tested { slot };
            if self.row_kind.is_some_and(|prev| prev != kind) {
                return None;
            }
            self.row_kind = Some(kind);
            self.effects.requires_is_int = true;
            self.tokens = rest;
            return Some((slot, negative));
        }
        let slot = *self.locals.get(var.text.as_str())?;
        if !self.mixed.contains(&slot) || Some(slot) == self.array_param {
            return None;
        }
        self.tested.insert(slot);
        self.tokens = rest;
        Some((slot, negative))
    }

    // True means there is no edge from this statement to the next statement.
    fn statement(
        &mut self,
        steps: &mut Vec<Step>,
        index: Option<usize>,
        depth: u8,
    ) -> Option<bool> {
        if self.output == Some(self.peek()?) {
            self.write_output(steps, index)?;
            return Some(false);
        }
        if self.output.is_some() && self.row.is_some() && self.peek()? == "continue" {
            self.sequence(&["continue", ";"])?;
            self.effects.complex_loop = true;
            self.remaining = self.remaining.checked_sub(1)?;
            steps.push(Step::Continue);
            return Some(true);
        }
        if self.peek()? == "return" {
            self.expect("return")?;
            let value = self.return_value(steps)?;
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
        let (comparison, args) = if Some(self.peek()?) == self.row
            && self.tokens.get(2).is_some_and(|token| token.text == "0")
            && self.tokens.get(1).is_some_and(|token| token.text == "[")
        {
            (Comparison::Equal, self.row_prefix(steps)?)
        } else if self.starts_predicate() {
            (
                Comparison::NotEqual,
                [self.predicate(steps)?, Value::Literal(0)],
            )
        } else if let Some((slot, non_int)) = self.type_test() {
            let comparison = if non_int {
                Comparison::Equal
            } else {
                Comparison::NotEqual
            };
            (comparison, [Value::NonInt(slot), Value::Literal(1)])
        } else {
            // PHP comparisons bind more tightly than bitwise &.
            let left = self.expression(steps, 2, 0)?;
            let comparison = match self.take()?.text.as_str() {
                "<" => Comparison::Less,
                "<=" => Comparison::LessEqual,
                ">" => Comparison::Greater,
                ">=" => Comparison::GreaterEqual,
                "===" => Comparison::Equal,
                "!==" => Comparison::NotEqual,
                _ => return None,
            };
            let right = self.expression(steps, 2, 0)?;
            (comparison, [left, right])
        };
        self.expect(")")?;

        let incoming = self.locals.clone();
        let before = self.unproven.clone();
        if let Value::NonInt(slot) = args[0]
            && matches!(comparison, Comparison::NotEqual)
        {
            self.unproven.remove(&slot);
        }
        let (yes, yes_exits) = self.block(index, depth + 1)?;
        let yes_locals = std::mem::replace(&mut self.locals, incoming);
        let yes_unproven = std::mem::replace(&mut self.unproven, before);
        if let Value::NonInt(slot) = args[0]
            && matches!(comparison, Comparison::Equal)
        {
            self.unproven.remove(&slot);
        }
        let (mut no, no_exits) = if self.peek()? == "else" {
            self.expect("else")?;
            self.block(index, depth + 1)?
        } else {
            (Vec::new(), false)
        };

        // Merge only reachable predecessors. New locals need a definition
        // on every incoming edge. A type is proven only if every edge agrees.
        if !yes_exits && no_exits {
            self.locals = yes_locals;
            self.unproven = yes_unproven;
        } else if !yes_exits {
            self.unproven.extend(yes_unproven);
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
            args,
            yes,
            no,
        });
        Some(yes_exits && no_exits)
    }

    fn decimal(&mut self) -> Option<i64> {
        let token = self.take()?;
        if token.kind != Kind::Integer || (token.text.len() > 1 && token.text.starts_with('0')) {
            return None;
        }
        token.text.parse().ok()
    }

    fn lookup(&mut self, steps: &mut Vec<Step>, array: usize, min: u8, depth: u8) -> Option<Value> {
        self.expect("[")?;
        let token = self.tokens.first()?;
        let key = if token.kind == Kind::Quoted {
            let raw = self.take()?.text.as_str();
            let quote = raw.chars().next()?;
            if !matches!(quote, '\'' | '"') {
                return None;
            }
            let key = raw.strip_prefix(quote)?.strip_suffix(quote)?;
            // Leave escape decoding to PHP. The module key table uses strlen.
            if key.contains(['\\', '\0']) {
                return None;
            }
            ArrayKey::Literal(key.to_owned())
        } else if self
            .locals
            .get(token.text.as_str())
            .is_some_and(|s| self.strings.contains(s))
        {
            ArrayKey::StringParam(self.string_parameter()?)
        } else {
            ArrayKey::Index(self.expression(steps, 0, depth + 1)?)
        };
        self.expect("]")?;
        // ?? binds below arithmetic and comparisons. Accept only a complete
        // coalescing expression, possibly inside its own parentheses.
        let default = if self.peek()? == "??" {
            if min != 0 {
                return None;
            }
            self.take()?;
            let negative = self.peek()? == "-";
            if negative {
                self.take()?;
            }
            let n = self.decimal()?;
            if !matches!(self.peek()?, ";" | ")" | "," | "]") {
                return None;
            }
            Some(if negative { -n } else { n })
        } else {
            None
        };
        self.remaining = self.remaining.checked_sub(1)?;
        self.effects.reads_keys = true;
        let dest = self.slot();
        steps.push(Step::Lookup {
            dest,
            array,
            key,
            default,
        });
        Some(Value::Slot(dest))
    }

    fn read_variable(&mut self, steps: &mut Vec<Step>, min: u8, depth: u8) -> Option<Value> {
        if self.peek()? == "$this" {
            self.take()?;
            self.expect("->")?;
            let field = self.take()?;
            if field.kind != Kind::Name {
                return None;
            }
            if self.peek()? == "(" {
                // Method names fold ASCII case, property names do not. Only
                // summaries from the current class can be substituted here.
                let Some(target) = self.methods?.get(&field.text.to_ascii_lowercase()) else {
                    self.rejection_reason = "unresolved_method";
                    return None;
                };
                let body = target.integer()?;
                self.effects.inlined_methods += 1 + body.effects.inlined_methods;
                if self.effects.inlined_methods > 32 {
                    return None;
                }
                self.effects.reads_properties |= body.effects.reads_properties;
                return self.expand(steps, depth, body, target.params.len(), false);
            }
            if self.peek()? == "[" {
                let table = self.table_property(&field.text, steps)?;
                return self.lookup(steps, table, min, depth);
            }
            if !self.properties?.contains(field.text.as_str()) {
                return None;
            }
            self.remaining = self.remaining.checked_sub(1)?;
            self.effects.reads_properties = true;
            let dest = self.slot();
            steps.push(Step::Property {
                dest,
                name: field.text.clone(),
            });
            return Some(Value::Slot(dest));
        }
        let name = self.variable()?;
        if Some(name) != self.row {
            let slot = *self.locals.get(name)?;
            if Some(slot) == self.array_param {
                return self.lookup(steps, slot, min, depth);
            }
            return (!self.strings.contains(&slot) && !self.unproven.contains(&slot))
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
                    Some(RowKind::Tested { slot }) => {
                        return (!self.unproven.contains(&slot)).then_some(Value::Slot(slot));
                    }
                    Some(_) => return None,
                    None => self.row_slot.unwrap_or_else(|| self.slot()),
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
            "%=" => Some(Op::Rem),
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

    fn static_call(&mut self, class: &str, steps: &mut Vec<Step>, depth: u8) -> Option<Value> {
        self.rejection_reason = "unresolved_method";
        let class = class.strip_prefix('\\')?;
        if !self.static_calls_allowed || class.eq_ignore_ascii_case(self.class?) {
            return None;
        }
        self.expect("::")?;
        let method = self.take()?;
        if method.kind != Kind::Name {
            return None;
        }
        let key = format!("{class}::{}", method.text.to_ascii_lowercase());
        let (target, external) = self.imports.static_method(&key)?;
        self.effects.inlined_static_calls += 1;
        if self.effects.inlined_static_calls > 32 {
            return None;
        }
        self.effects.bindings.insert(key);
        self.rejection_reason = "unsupported_body";
        self.expand(
            steps,
            depth,
            target.integer()?,
            target.params.len(),
            external,
        )
    }

    fn is_string_builtin(&self, name: &str, builtin: &str) -> bool {
        name.strip_prefix('\\') == Some(builtin) || (self.bare_builtins && name == builtin)
    }

    fn string_parameter(&mut self) -> Option<usize> {
        let name = self.variable()?;
        let slot = *self.locals.get(name)?;
        self.strings.contains(&slot).then_some(slot)
    }

    fn string_read(&mut self, steps: &mut Vec<Step>, byte: bool, depth: u8) -> Option<usize> {
        self.expect("(")?;
        let source = self.string_parameter()?;
        let offset = if byte {
            self.effects.uses_ord = true;
            self.expect("[")?;
            let offset = self.expression(steps, 0, depth + 1)?;
            self.expect("]")?;
            Some(offset)
        } else {
            self.effects.uses_strlen = true;
            None
        };
        self.expect(")")?;
        self.remaining = self.remaining.checked_sub(1)?;
        let dest = self.slot();
        steps.push(Step::ReadString {
            dest,
            source,
            offset,
        });
        Some(dest)
    }

    fn call(&mut self, steps: &mut Vec<Step>, depth: u8) -> Option<Value> {
        let name = self.take()?.text.to_ascii_lowercase();
        if self.peek()? == "::" {
            return self.static_call(&name, steps, depth);
        }
        if matches!(name.as_str(), "constant" | r"\constant") {
            return self.constant_call(steps, name == "constant");
        }
        if self.output.is_some()
            && (name == r"\ord" || (name == "ord" && self.allow_unqualified))
            && self.tokens.get(1).is_some_and(|t| t.kind == Kind::Quoted)
        {
            self.expect("(")?;
            let [b'\'', byte, b'\''] = self.take()?.text.as_bytes() else {
                return None;
            };
            if !byte.is_ascii() {
                return None;
            }
            self.expect(")")?;
            self.effects.uses_ord = true;
            self.effects.bare_ord |= name == "ord";
            return Some(Value::Literal(i64::from(*byte)));
        }
        if self.is_string_builtin(&name, "strcmp") {
            return self.string_call(steps, "strcmp", StringOp::Compare, false);
        }
        let byte = self.is_string_builtin(&name, "ord");
        if byte || self.is_string_builtin(&name, "strlen") {
            return Some(Value::Slot(self.string_read(steps, byte, depth)?));
        }
        if self.scope != Scope::Method
            && (name == "\\intdiv" || (self.scope == Scope::Global && name == "intdiv"))
        {
            self.expect("(")?;
            let dividend = self.expression(steps, 0, depth + 1)?;
            self.expect(",")?;
            let divisor = self.expression(steps, 0, depth + 1)?;
            self.expect(")")?;
            self.effects.uses_intdiv = true;
            return self.binary(steps, Op::IntDiv, [dividend, divisor]);
        }
        let (callee, external) = if let Some(&index) = self.callees.get(&name) {
            (&self.kernels[index], false)
        } else {
            // Imports and PHP's namespace-to-global fallback can change an
            // unqualified call. Only the global prefix is unambiguous.
            let absolute = name
                .strip_prefix('\\')
                .or_else(|| (self.scope == Scope::Global).then_some(name.as_str()));
            let Some(target) = absolute.and_then(|key| self.imports.lookup(key)) else {
                self.rejection_reason = "unresolved_call";
                return None;
            };
            self.effects
                .bindings
                .insert(target.name.to_ascii_lowercase());
            (target, true)
        };
        let body = callee.integer()?;
        if !body.effects.can_inline() {
            return None;
        }
        self.effects.inlined_functions += 1;
        self.expand(steps, depth, body, callee.params.len(), external)
    }

    fn expand(
        &mut self,
        steps: &mut Vec<Step>,
        depth: u8,
        callee: &IntegerBody,
        arity: usize,
        external: bool,
    ) -> Option<Value> {
        // A boolean slot stores 0 or 1 internally. PHP still distinguishes
        // true from 1 at strict comparisons and typed return boundaries.
        if callee.effects.returns_bool {
            return None;
        }
        self.expect("(")?;
        let mut args = Vec::new();
        for i in 0..arity {
            if i != 0 {
                self.expect(",")?;
            }
            args.push(if callee.strings.contains(&i) {
                Value::Slot(self.string_parameter()?)
            } else {
                self.expression(steps, 0, depth + 1)?
            });
        }
        self.expect(")")?;

        // Evaluate arguments first, including those unused by the callee.
        // Remap each local and intermediate to a fresh slot.
        self.effects.include(&callee.effects, external);
        let mut inline = Inline {
            args: &args,
            offset: self.slots,
            remaining: &mut self.remaining,
        };
        self.slots += callee.slots - args.len();
        inline.copy(&callee.steps, steps, 0)?;
        let RegionResult::Integer(result) = callee.result else {
            return None;
        };
        Some(inline.remap(result))
    }

    // Precedence climbing, with left-associative PHP operators. Flat steps
    // preserve intermediate overflow checks even for unused call arguments.
    fn expression(&mut self, steps: &mut Vec<Step>, min: u8, depth: u8) -> Option<Value> {
        if depth >= 64 {
            return None;
        }
        let token = self.tokens.first()?;
        let mut lhs = match token.kind {
            Kind::Variable => self.read_variable(steps, min, depth)?,
            Kind::Integer => Value::Literal(self.decimal()?),
            Kind::Name => self.call(steps, depth)?,
            Kind::Other if token.text.starts_with('\\') => self.call(steps, depth)?,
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
                "%" => (3, Op::Rem),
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
            // Mixed and nullable parameters receive only proven integer arguments.
            // Retain the runtime builtin guard even when the test folds.
            Value::NonInt(_) => Value::Literal(0),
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
                Step::Strings {
                    dest,
                    op,
                    ref args,
                    negate,
                } => {
                    let mut args = args.clone();
                    for arg in &mut args {
                        if let Text::Param(i) = arg {
                            let Value::Slot(mapped) = self.remap(Value::Slot(*i)) else {
                                return None;
                            };
                            *i = mapped;
                        }
                    }
                    Step::Strings {
                        dest: self.local(dest),
                        op,
                        args,
                        negate,
                    }
                }
                Step::ReadString {
                    dest,
                    source,
                    offset,
                } => {
                    let Value::Slot(source) = self.remap(Value::Slot(source)) else {
                        return None;
                    };
                    Step::ReadString {
                        dest: self.local(dest),
                        source,
                        offset: offset.map(|v| self.remap(v)),
                    }
                }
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
                Step::Property { dest, ref name } => Step::Property {
                    dest: self.local(dest),
                    name: name.clone(),
                },
                Step::Continue
                | Step::NextTable { .. }
                | Step::Table { .. }
                | Step::Constant { .. }
                | Step::FirstByte { .. }
                | Step::StoreIndex { .. }
                | Step::Append(_)
                | Step::StoreKey(_)
                | Step::Loop { .. }
                | Step::Each { .. }
                | Step::Field { .. }
                | Step::Lookup { .. } => return None,
            });
        }
        Some(())
    }
}

#[cfg(test)]
#[test]
fn closures_do_not_publish_linkable_summaries() {
    let unit = crate::frontend::parse(
        r#"<?php declare(strict_types=1);
function scale(int $x): int { return $x * 2; }
$f = fn(int $x): int => $x + 1;
$g = function (int $x): int { return $x - 1; };"#
            .to_owned(),
    )
    .unwrap();
    let exports = Exports::resolve(std::iter::once(&unit));
    assert_eq!(exports.0.len(), 1);
    assert!(exports.imports(1).lookup("scale").is_some());
}

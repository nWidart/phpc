// PHP already validated the grammar. Admit only complete, pure integer
// functions. Failure at any point discards this candidate and ends the prefix.
use crate::ir::{Kernel, Op, Step, Value};
use serde::Deserialize;
use std::collections::HashMap;

#[derive(Deserialize, PartialEq)]
enum Kind {
    Variable,
    Integer,
    Name,
    Other,
}

#[derive(Deserialize)]
pub struct Token {
    pos: usize,
    line: usize,
    pub text: String,
    kind: Kind,
}

pub fn functions(namespace: &str, mut tokens: &[Token]) -> Vec<Kernel> {
    let mut kernels = Vec::new();
    let mut callees = HashMap::new();
    while !tokens.is_empty() {
        let mut parser = Parser {
            tokens,
            callees: &callees,
            kernels: &kernels,
            // Bound code growth even for chains of repeated calls.
            remaining: 512,
            locals: HashMap::new(),
            slots: 0,
            arity: 0,
        };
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
    kernels
}

struct Parser<'a, 'scope> {
    tokens: &'a [Token],
    callees: &'scope HashMap<String, usize>,
    kernels: &'scope [Kernel],
    remaining: usize,
    locals: HashMap<&'a str, usize>,
    slots: usize,
    arity: usize,
}

impl<'a> Parser<'a, '_> {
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
        if name.kind != Kind::Name {
            return None;
        }
        self.expect("(")?;
        let mut params = Vec::new();
        loop {
            self.expect("int")?;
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
        self.expect(")")?;
        self.expect(":")?;
        self.expect("int")?;
        self.expect("{")?;
        let start = self.tokens.first()?.pos;
        let mut steps = Vec::new();
        let mut loop_seen = false;
        while self.peek()? != "return" {
            if self.peek()? == "for" && !loop_seen {
                self.remaining = self.remaining.checked_sub(1)?;
                steps.push(self.counted_loop()?);
                loop_seen = true;
            } else {
                self.assignment(&mut steps, None)?;
            }
        }
        self.expect("return")?;
        let expression = self.tokens;
        let result = self.expression(&mut steps, 0, 0)?;
        let last = &expression[expression.len() - self.tokens.len() - 1];
        let end = self.take()?;
        if end.text != ";" || steps.is_empty() {
            return None;
        }
        self.expect("}")?;
        let mut kernel = Kernel {
            name: name.text.clone(),
            line,
            params,
            slots: self.slots,
            steps,
            result,
            on_overflow: start..end.pos + 1,
        };
        if kernel.leaf().is_some() {
            kernel.on_overflow = expression[0].pos..last.pos + last.text.len();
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
        if limit >= self.arity {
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
        self.expect("{")?;
        let mut body = Vec::new();
        while self.peek()? != "}" {
            self.assignment(&mut body, Some(index))?;
        }
        self.expect("}")?;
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

    fn assignment(&mut self, steps: &mut Vec<Step>, index: Option<usize>) -> Option<()> {
        let name = self.variable()?;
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
        let name = self.take()?.text.to_ascii_lowercase();
        let callee = &self.kernels[*self.callees.get(&name)?];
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
        self.remaining = self.remaining.checked_sub(callee.steps.len())?;
        let offset = self.slots;
        self.slots += callee.slots - args.len();
        let local = |slot: usize| offset + (slot - args.len());
        let remap = |v| match v {
            Value::Slot(i) if i < args.len() => args[i],
            Value::Slot(i) => Value::Slot(local(i)),
            literal => literal,
        };
        for step in &callee.steps {
            steps.push(match *step {
                Step::Binary { dest, op, args } => Step::Binary {
                    dest: local(dest),
                    op,
                    args: args.map(remap),
                },
                Step::Set { dest, value } => Step::Set {
                    dest: local(dest),
                    value: remap(value),
                },
                Step::Loop { .. } => return None,
            });
        }
        Some(remap(callee.result))
    }

    // Precedence climbing, with left-associative PHP operators. Flat steps
    // preserve intermediate overflow checks even for unused call arguments.
    fn expression(&mut self, steps: &mut Vec<Step>, min: u8, depth: u8) -> Option<Value> {
        if depth >= 64 {
            return None;
        }
        let token = self.tokens.first()?;
        let mut lhs = match token.kind {
            Kind::Variable => {
                let name = self.variable()?;
                Value::Slot(*self.locals.get(name)?)
            }
            Kind::Integer => {
                let digits = &self.take()?.text;
                if digits.len() > 1 && digits.starts_with('0') {
                    return None;
                }
                Value::Literal(digits.parse().ok()?)
            }
            Kind::Name => self.call(steps, depth)?,
            Kind::Other if token.text == "-" => {
                self.expect("-")?;
                let operand = self.expression(steps, 4, depth + 1)?;
                self.binary(steps, Op::Sub, [Value::Literal(0), operand])?
            }
            Kind::Other if token.text == "(" => {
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

use super::{Kind, Parser, Scope};
use crate::ir::{Step, StringOp, Text, Value};

const PREDICATES: [(&str, StringOp); 3] = [
    ("str_starts_with", StringOp::Starts),
    ("str_ends_with", StringOp::Ends),
    ("str_contains", StringOp::Contains),
];

impl Parser<'_, '_> {
    fn starts_text(&self) -> bool {
        self.tokens.first().is_some_and(|t| {
            t.kind == Kind::Quoted
                || self
                    .locals
                    .get(t.text.as_str())
                    .is_some_and(|slot| self.strings.contains(slot))
        })
    }

    fn text_operand(&mut self) -> Option<Text> {
        if self.tokens.first()?.kind != Kind::Quoted {
            return Some(Text::Param(self.string_parameter()?));
        }
        let raw = self.take()?.text.as_str();
        let quote = raw.chars().next()?;
        if !matches!(quote, '\'' | '"') {
            return None;
        }
        let value = raw.strip_prefix(quote)?.strip_suffix(quote)?;
        // Escapes require PHP decoding. Persistent keys use C string lengths.
        if value.contains(['\\', '\0']) {
            return None;
        }
        Some(Text::Literal(value.into()))
    }

    pub(super) fn return_value(&mut self, steps: &mut Vec<Step>) -> Option<Value> {
        if !self.effects.returns_bool {
            return self.expression(steps, 0, 0);
        }
        if let Some(raw) = self.peek() {
            let name = raw.strip_prefix('\\').unwrap_or(raw);
            if (raw.starts_with('\\') || matches!(self.scope, Scope::Global | Scope::Namespaced))
                && matches!(name, "true" | "false")
            {
                self.take()?;
                return Some(Value::Literal(i64::from(name == "true")));
            }
        }
        self.predicate(steps)
    }

    pub(super) fn starts_predicate(&self) -> bool {
        let offset = usize::from(self.peek() == Some("!"));
        self.starts_text()
            || self.tokens.get(offset).is_some_and(|token| {
                let raw = token.text.to_ascii_lowercase();
                PREDICATES
                    .iter()
                    .any(|(name, _)| self.is_string_builtin(&raw, name))
            })
    }

    // Keep PHP's && precedence and emit the right side only on the edge
    // where it is evaluated. Both edges assign the boolean result slot.
    pub(super) fn predicate(&mut self, steps: &mut Vec<Step>) -> Option<Value> {
        self.logical(steps, 0)
    }

    fn logical(&mut self, steps: &mut Vec<Step>, level: usize) -> Option<Value> {
        let Some(operator) = ["||", "&&"].get(level).copied() else {
            return self.test_atom(steps);
        };
        let mut left = self.logical(steps, level + 1)?;
        while self.peek()? == operator {
            self.take()?;
            self.remaining = self.remaining.checked_sub(3)?;
            let dest = self.slot();
            let mut rhs = Vec::new();
            let value = self.logical(&mut rhs, level + 1)?;
            rhs.push(Step::Set { dest, value });
            let and = operator == "&&";
            let constant = vec![Step::Set {
                dest,
                value: Value::Literal(i64::from(!and)),
            }];
            let (yes, no) = if and {
                (rhs, constant)
            } else {
                (constant, rhs)
            };
            steps.push(Step::Branch {
                comparison: crate::ir::Comparison::NotEqual,
                args: [left, Value::Literal(0)],
                yes,
                no,
            });
            left = Value::Slot(dest);
        }
        Some(left)
    }

    fn test_atom(&mut self, steps: &mut Vec<Step>) -> Option<Value> {
        if self.starts_text() {
            let first = self.text_operand()?;
            let negate = match self.take()?.text.as_str() {
                "===" => false,
                "!==" => true,
                _ => return None,
            };
            let second = self.text_operand()?;
            return self.emit_strings(steps, StringOp::Equal, [first, second], negate);
        }
        let negate = self.peek()? == "!";
        if negate {
            self.take()?;
        }
        let name = self.take()?.text.to_ascii_lowercase();
        let (builtin, op) = PREDICATES
            .into_iter()
            .find(|(builtin, _)| self.is_string_builtin(&name, builtin))?;
        self.string_call(steps, builtin, op, negate)
    }

    pub(super) fn string_call(
        &mut self,
        steps: &mut Vec<Step>,
        name: &'static str,
        op: StringOp,
        negate: bool,
    ) -> Option<Value> {
        self.expect("(")?;
        let first = self.text_operand()?;
        self.expect(",")?;
        let second = self.text_operand()?;
        self.expect(")")?;
        self.effects.string_builtins.insert(name);
        self.emit_strings(steps, op, [first, second], negate)
    }

    fn emit_strings(
        &mut self,
        steps: &mut Vec<Step>,
        op: StringOp,
        args: [Text; 2],
        negate: bool,
    ) -> Option<Value> {
        self.remaining = self.remaining.checked_sub(1)?;
        let dest = self.slot();
        steps.push(Step::Strings {
            dest,
            op,
            args,
            negate,
        });
        Some(Value::Slot(dest))
    }
}

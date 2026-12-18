// Resolve names against live Zend tables, never the build host.
use super::{Kind, Parser, Scope};
use crate::ir::{ConstantName, RowKind, Step, Value};

impl Parser<'_, '_> {
    pub(super) fn constant_call(&mut self, steps: &mut Vec<Step>, bare: bool) -> Option<Value> {
        if bare && !self.allow_unqualified {
            return None;
        }
        self.expect("(")?;
        let late = self.peek()? == "static";
        if late {
            if self.scope != Scope::Method {
                return None;
            }
            self.sequence(&["static", "::", "class", ".", "'::'", "."])?;
        }
        let name = if Some(self.peek()?) == self.row {
            self.string_row()?;
            ConstantName::Row
        } else {
            ConstantName::Parameter(self.string_parameter()?)
        };
        self.expect(")")?;
        self.effects.uses_constant = true;
        self.effects.bare_constant |= bare;
        self.effects.late_static |= late;
        self.remaining = self.remaining.checked_sub(1)?;
        let dest = self.slot();
        steps.push(Step::Constant { dest, name, late });
        Some(Value::Slot(dest))
    }

    fn string_row(&mut self) -> Option<()> {
        if self.output.is_none()
            || self.variable()? != self.row?
            || self.row_kind.is_some_and(|kind| kind != RowKind::String)
        {
            return None;
        }
        self.row_kind = Some(RowKind::String);
        Some(())
    }

    // Only the exact first-byte comparison. Numeric comparisons and string
    // escape decoding have different PHP semantics.
    pub(super) fn row_prefix(&mut self, steps: &mut Vec<Step>) -> Option<[Value; 2]> {
        self.string_row()?;
        self.sequence(&["[", "0", "]", "==="])?;
        let literal = self.take()?;
        let [b'\'', byte, b'\''] = literal.text.as_bytes() else {
            return None;
        };
        if literal.kind != Kind::Quoted || !byte.is_ascii() {
            return None;
        }
        let dest = self.slot();
        self.remaining = self.remaining.checked_sub(1)?;
        steps.push(Step::FirstByte { dest });
        Some([Value::Slot(dest), Value::Literal(i64::from(*byte))])
    }
}

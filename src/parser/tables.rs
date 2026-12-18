use super::{Kind, Parser};
use crate::ir::{ConstantName, Step, Value};

impl<'a> Parser<'a, '_> {
    // The first table becomes read-only at the second initializer. Keep
    // both out of the ordinary local-variable and alias machinery.
    pub(super) fn next_table(&mut self, steps: &mut Vec<Step>) -> Option<()> {
        let name = self.variable()?;
        if self.previous.is_some() || self.locals.contains_key(name) || !self.wrote_output {
            return None;
        }
        self.sequence(&["=", "[", "]", ";"])?;
        self.remaining = self.remaining.checked_sub(1)?;
        let dest = self.slot();
        self.tables.insert(dest);
        self.previous = Some((self.output.replace(name)?, dest));
        self.wrote_output = false;
        self.effects.intermediate_array = true;
        steps.push(Step::NextTable { dest });
        Some(())
    }

    pub(super) fn table_property(
        &mut self,
        field: &'a str,
        steps: &mut Vec<Step>,
    ) -> Option<usize> {
        if self.output.is_none() || !self.array_properties?.contains(field) {
            return None;
        }
        self.remaining = self.remaining.checked_sub(1)?;
        self.effects.reads_properties = true;
        self.effects.reads_tables = true;
        let dest = self.slot();
        self.tables.insert(dest);
        steps.push(Step::Table {
            dest,
            name: field.to_owned(),
        });
        Some(dest)
    }

    pub(super) fn iteration_source(&mut self, steps: &mut Vec<Step>) -> Option<usize> {
        if self.peek()? == "$this" {
            self.sequence(&["$this", "->"])?;
            let field = self.take()?;
            if field.kind != Kind::Name {
                return None;
            }
            return self.table_property(&field.text, steps);
        }
        if let Some((name, slot)) = self.previous
            && name == self.peek()?
        {
            self.take()?;
            self.used_previous = true;
            return Some(slot);
        }
        let name = self.variable()?;
        let array = *self.locals.get(name)?;
        if self.mixed.contains(&array) {
            if self.output.is_none()
                || (self.tested.contains(&array) && self.array_param != Some(array))
                || self.array_param.is_some_and(|p| p != array)
            {
                return None;
            }
            self.array_param = Some(array);
            self.tested.insert(array);
        }
        (Some(array) == self.array_param).then_some(array)
    }

    fn literal_constant(&mut self, steps: &mut Vec<Step>, late: bool) -> Option<Value> {
        let token = self.take()?;
        let name = if late {
            self.class?;
            self.effects.late_static = true;
            token.text.as_str()
        } else {
            token.text.strip_prefix('\\')?
        };
        if name.is_empty() || !name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_') {
            return None;
        }
        self.remaining = self.remaining.checked_sub(1)?;
        let dest = self.slot();
        steps.push(Step::Constant {
            dest,
            name: ConstantName::Literal(name.to_owned()),
            late,
        });
        Some(Value::Slot(dest))
    }

    pub(super) fn write_output(
        &mut self,
        steps: &mut Vec<Step>,
        index: Option<usize>,
    ) -> Option<()> {
        self.take()?;
        self.expect("[")?;
        let key = self.peek()?;
        let computed = if key.starts_with('\\') && self.tokens.get(1)?.text == "]" {
            Some(self.literal_constant(steps, false)?)
        } else if index.is_none() && self.row.is_none() {
            return None;
        } else if matches!(key, "constant" | r"\constant") {
            self.take()?;
            Some(self.constant_call(steps, key == "constant")?)
        } else if let Some(counter) = index
            && self.locals.get(key) == Some(&counter)
        {
            self.take()?;
            Some(Value::Slot(counter))
        } else {
            if key != "]" {
                self.expect(self.row_key?)?;
            }
            None
        };
        self.sequence(&["]", "="])?;
        let value = if self.peek()? == "static" {
            self.sequence(&["static", "::"])?;
            self.literal_constant(steps, true)?
        } else {
            self.expression(steps, 0, 0)?
        };
        self.expect(";")?;
        self.remaining = self.remaining.checked_sub(1)?;
        steps.push(if let Some(index) = computed {
            Step::StoreIndex { index, value }
        } else if key != "]" {
            Step::StoreKey(value)
        } else {
            Step::Append(value)
        });
        self.wrote_output = true;
        Some(())
    }
}

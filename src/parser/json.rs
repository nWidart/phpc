// Recognize a complete decoder, its guards and a call to a known reduction.
// The reader accepts a subset of valid inputs. Every miss runs the whole
// original PHP body, including exception construction and validation order.
use super::{Kind, Parser};
use crate::ir::{Body, JsonField, JsonPlan, Kernel, RowKind, Step};

impl<'a> Parser<'a, '_> {
    fn fresh_variable(&mut self) -> Option<&'a str> {
        let name = self.variable()?;
        self.define(name)?;
        Some(name)
    }

    fn property(&mut self) -> Option<&'a str> {
        let token = self.take()?;
        (token.kind == Kind::Name
            && token
                .text
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_'))
        .then_some(&token.text)
    }

    fn bound(&mut self) -> Option<i64> {
        let token = self.take()?;
        if token.kind != Kind::Integer || (token.text.len() > 1 && token.text.starts_with('0')) {
            return None;
        }
        token.text.parse().ok()
    }

    // Only accept a single throw. Anything observable on a successful path
    // (including trailing statements in the loop) must stop recognition.
    fn rejection(&mut self, index: Option<&str>) -> Option<()> {
        self.sequence(&[")", "{", "throw", "new", "InvalidArgumentException", "("])?;
        let message = self.take()?;
        if message.kind != Kind::Quoted {
            if message.text != "\"" || self.take()?.kind != Kind::Text {
                return None;
            }
            self.expect(index?)?;
            if self.take()?.kind != Kind::Text {
                return None;
            }
            self.expect("\"")?;
        }
        self.sequence(&[")", ";", "}"])
    }

    fn range_guard(&mut self, var: &str, name: &str, index: Option<&str>) -> Option<JsonField> {
        self.sequence(&["if", "(", "!", "is_int", "(", var, ")", "||", var, "<"])?;
        let min = self.bound()?;
        self.sequence(&["||", var, ">"])?;
        let max = self.bound()?;
        self.rejection(index)?;
        (min <= max).then(|| JsonField {
            name: name.to_owned(),
            min,
            max,
        })
    }

    fn row_field(&mut self, row: &str) -> Option<(&'a str, &'a str)> {
        let var = self.fresh_variable()?;
        self.sequence(&["=", row, "->"])?;
        let key = self.property()?;
        self.sequence(&["??", "null", ";"])?;
        Some((var, key))
    }

    // A nonnumeric identifier stays an object key in PHP and needs no JSON
    // escaping. Only an already proven integer decoder may supply the value.
    fn json_response(&mut self, name: String, line: usize, input: &str) -> Option<Kernel> {
        self.sequence(&["string", "{"])?;
        let start = self.tokens.first()?.pos;
        self.sequence(&["return", "json_encode", "(", "["])?;
        let key = self.take()?;
        if key.kind != Kind::Quoted {
            return None;
        }
        let key = key.text.strip_prefix('\'')?.strip_suffix('\'')?;
        if key.as_bytes().first()?.is_ascii_digit()
            || !key.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
        {
            return None;
        }
        self.expect("=>")?;
        let target = self.take()?;
        let decoder = self.kernels.iter().position(|k| {
            matches!(k.body, Body::Json(_)) && k.name.eq_ignore_ascii_case(&target.text)
        })?;
        self.sequence(&[
            "(",
            input,
            ")",
            "]",
            ",",
            "JSON_THROW_ON_ERROR",
            ")",
            ".",
            "\"\\n\"",
        ])?;
        let end = self.tokens.first()?.pos + 1;
        self.sequence(&[";", "}"])?;
        Some(Kernel {
            name,
            line,
            params: vec![input.to_owned()],
            on_overflow: start..end,
            body: Body::JsonResponse {
                decoder,
                key: key.to_owned(),
            },
        })
    }

    pub(super) fn json_function(&mut self, name: String, line: usize) -> Option<Kernel> {
        self.expect("string")?;
        let input = self.fresh_variable()?;
        self.sequence(&[")", ":"])?;
        if self.peek()? == "string" {
            return self.json_response(name, line, input);
        }
        self.sequence(&["int", "{"])?;
        let start = self.tokens.first()?.pos;
        let root = self.fresh_variable()?;
        self.sequence(&[
            "=",
            "json_decode",
            "(",
            input,
            ",",
            "false",
            ",",
            "16",
            ",",
            "JSON_THROW_ON_ERROR",
            ")",
            ";",
        ])?;

        self.sequence(&["if", "(", "!", "is_array", "(", root, "->"])?;
        let list = self.property()?;
        self.sequence(&[
            "??", "null", ")", "||", "count", "(", root, "->", list, ")", "<",
        ])?;
        let min_rows = usize::try_from(self.bound()?).ok()?;
        self.sequence(&["||", "count", "(", root, "->", list, ")", ">"])?;
        let max_rows = usize::try_from(self.bound()?).ok()?;
        self.rejection(None)?;
        if min_rows == 0 || min_rows > max_rows || max_rows > 1000 {
            return None;
        }

        let option_var = self.fresh_variable()?;
        self.sequence(&["=", "property_exists", "(", root, ","])?;
        let literal = self.take()?;
        self.sequence(&[")", "?", root, "->"])?;
        let key = self.property()?;
        if key == list || literal.text != format!("'{key}'") {
            return None;
        }
        self.expect(":")?;
        let default_option = self.bound()?;
        self.expect(";")?;
        let option = self.range_guard(option_var, key, None)?;
        if !(option.min..=option.max).contains(&default_option) {
            return None;
        }

        self.sequence(&["foreach", "(", root, "->", list, "as"])?;
        let index = self.fresh_variable()?;
        self.expect("=>")?;
        let row = self.fresh_variable()?;
        self.sequence(&[")", "{"])?;
        let (a, first) = self.row_field(row)?;
        let (b, second) = self.row_field(row)?;
        if first == second {
            return None;
        }
        let fields = [
            self.range_guard(a, first, Some(index))?,
            self.range_guard(b, second, Some(index))?,
        ];
        self.sequence(&["}", "return"])?;
        let target = self.take()?;
        let consumer = self
            .kernels
            .iter()
            .position(|k| k.name.eq_ignore_ascii_case(&target.text))?;
        let callee = &self.kernels[consumer];
        let body = callee.integer()?;
        if callee.params.len() != 2
            || !matches!(body.result, crate::ir::RegionResult::Integer(_))
            || !body.effects.bindings.is_empty()
            || body.effects.requires_is_int
            || !body.strings.is_empty()
            || !body.mixed.is_empty()
            || !body.nullable.is_empty()
            || body.array_param != Some(0)
            || !supported(&body.steps, &fields)
        {
            return None;
        }
        self.sequence(&["(", root, "->", list, ",", option_var, ")"])?;
        let end = self.tokens.first()?.pos + 1;
        self.sequence(&[";", "}"])?;
        Some(Kernel {
            name,
            line,
            params: vec![input.to_owned()],
            on_overflow: start..end,
            body: Body::Json(Box::new(JsonPlan {
                list: list.to_owned(),
                min_rows,
                max_rows,
                fields,
                option,
                default_option,
                consumer,
            })),
        })
    }
}

// A validated row can substitute only for reads of those exact properties,
// including reads nested in branches. The consumer must use object syntax.
fn supported(steps: &[Step], fields: &[JsonField; 2]) -> bool {
    steps.iter().all(|step| match step {
        Step::Field { key, .. } => fields.iter().any(|field| field.name == *key),
        Step::Each { kind, body, .. } => *kind == RowKind::StdClass && supported(body, fields),
        Step::Branch { yes, no, .. } => supported(yes, fields) && supported(no, fields),
        Step::Set { .. } | Step::Binary { .. } | Step::Exit { .. } | Step::Join { .. } => true,
        Step::Continue
        | Step::NextTable { .. }
        | Step::Table { .. }
        | Step::FirstByte { .. }
        | Step::Constant { .. }
        | Step::StoreIndex { .. }
        | Step::Append(_)
        | Step::StoreKey(_)
        | Step::Loop { .. }
        | Step::Lookup { .. }
        | Step::Strings { .. }
        | Step::ReadString { .. }
        | Step::Property { .. } => false,
    })
}

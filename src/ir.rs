use std::ops::Range;

// Parameters occupy the first slots in declaration
// order. Locals and intermediate results never alias variables outside the call.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Value {
    Slot(usize),
    Literal(i64),
    NonInt(usize),
}

#[derive(Clone, Copy)]
pub enum Op {
    Add,
    Sub,
    Mul,
    And,
    IntDiv,
    Rem,
}

#[derive(Clone, Copy)]
pub enum Comparison {
    Less,
    LessEqual,
    Greater,
    GreaterEqual,
    Equal,
    NotEqual,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum RowKind {
    // Loaded once per iteration, before any branches in the body.
    Integer { slot: usize },
    Tested { slot: usize },
    String,
    Array,
    StdClass,
}

pub enum ArrayKey {
    Literal(String),
    StringParam(usize),
    Index(Value),
}

pub enum ConstantName {
    Literal(String),
    Row,
    Parameter(usize),
}

#[derive(Clone)]
pub enum Text {
    Param(usize),
    Literal(String),
}

#[derive(Clone, Copy)]
pub enum StringOp {
    Equal,
    Starts,
    Ends,
    Contains,
    Compare,
}

pub enum Step {
    Strings {
        dest: usize,
        op: StringOp,
        args: [Text; 2],
        negate: bool,
    },
    Table {
        dest: usize,
        name: String,
    },
    NextTable {
        dest: usize,
    },
    Continue,
    Constant {
        dest: usize,
        name: ConstantName,
        late: bool,
    },
    FirstByte {
        dest: usize,
    },
    StoreIndex {
        index: Value,
        value: Value,
    },
    Append(Value),
    StoreKey(Value),
    Lookup {
        dest: usize,
        array: usize,
        key: ArrayKey,
        default: Option<i64>,
    },
    Property {
        dest: usize,
        name: String,
    },
    // All nonterminal returns in a region share a result slot and exit label.
    Exit {
        dest: usize,
        value: Value,
    },
    Join {
        dest: usize,
    },
    Binary {
        dest: usize,
        op: Op,
        args: [Value; 2],
    },
    Set {
        dest: usize,
        value: Value,
    },
    Branch {
        comparison: Comparison,
        args: [Value; 2],
        yes: Vec<Step>,
        no: Vec<Step>,
    },
    Each {
        array: usize,
        keyed: bool,
        kind: RowKind,
        body: Vec<Step>,
    },
    // A missing offset reads the byte length. An offset reads ord($s[$i]).
    ReadString {
        dest: usize,
        source: usize,
        offset: Option<Value>,
    },
    Field {
        dest: usize,
        key: String,
    },
    Loop {
        index: usize,
        start: i64,
        limit: usize,
        inclusive: bool,
        body: Vec<Step>,
    },
}

impl Step {
    // Set is the only instruction that can overwrite an existing local.
    // The parser forbids nested loops, so reject them conservatively.
    pub fn writes_to(&self, slot: usize) -> bool {
        match self {
            Self::Set { dest, .. } => *dest == slot,
            Self::Branch { yes, no, .. } => yes.iter().chain(no).any(|s| s.writes_to(slot)),
            Self::Loop { .. } | Self::Each { .. } => true,
            _ => false,
        }
    }
}

pub struct Kernel {
    pub name: String,
    pub line: usize,
    pub params: Vec<String>,
    pub body: Body,
    // The exact PHP replay span (expression, bounded loop or whole body).
    pub on_overflow: Range<usize>,
}

pub enum Body {
    Integer(Box<IntegerBody>),
    Json(Box<JsonPlan>),
    JsonResponse { decoder: usize, key: String },
}

#[derive(serde::Serialize)]
pub struct JsonField {
    pub name: String,
    pub min: i64,
    pub max: i64,
}

#[derive(serde::Serialize)]
pub struct JsonPlan {
    pub list: String,
    pub min_rows: usize,
    pub max_rows: usize,
    pub fields: [JsonField; 2],
    pub option: JsonField,
    pub default_option: i64,
    // Index of the already verified foreach function consuming the rows.
    pub consumer: usize,
}

// Summaries exist only for fully lowered, replayable integer bodies. No
// summary for a PHP call means it may have effects and cannot be bypassed.
#[derive(Default, serde::Serialize)]
pub struct Effects {
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub returns_bool: bool,
    #[serde(skip_serializing_if = "std::collections::BTreeSet::is_empty")]
    pub string_builtins: std::collections::BTreeSet<&'static str>,
    pub bindings: std::collections::BTreeSet<String>,
    pub requires_is_int: bool,
    pub uses_intdiv: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub uses_strlen: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub uses_ord: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub reads_properties: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub uses_constant: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub bare_constant: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub late_static: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub bare_ord: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub reads_tables: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub intermediate_array: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub complex_loop: bool,
    #[serde(skip_serializing_if = "is_zero")]
    pub inlined_methods: usize,
    #[serde(skip_serializing_if = "is_zero")]
    pub inlined_functions: usize,
    #[serde(skip_serializing_if = "is_zero")]
    pub inlined_static_calls: usize,
    pub iterates: bool,
    pub reads_rows: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub reads_keys: bool,
    pub linked_depth: usize,
}

fn is_zero(value: &usize) -> bool {
    *value == 0
}

impl Effects {
    pub fn can_inline(&self) -> bool {
        !self.returns_bool
            && self.inlined_methods == 0
            && !self.uses_constant
            && !self.reads_properties
            && !self.iterates
            && !self.reads_rows
            && !self.reads_keys
    }

    pub fn include(&mut self, callee: &Self, external: bool) {
        self.string_builtins.extend(&callee.string_builtins);
        self.bindings.extend(callee.bindings.iter().cloned());
        self.inlined_functions += callee.inlined_functions;
        self.requires_is_int |= callee.requires_is_int;
        self.uses_intdiv |= callee.uses_intdiv;
        self.uses_strlen |= callee.uses_strlen;
        self.uses_ord |= callee.uses_ord;
        self.linked_depth = self
            .linked_depth
            .max(callee.linked_depth + usize::from(external));
    }
}

#[derive(Clone, Copy)]
pub struct Closure {
    pub arrow: bool,
    // Captures follow the declared parameters in the private helper call.
    pub captures: usize,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum RegionResult {
    Integer(Value),
    Array,
}

pub struct IntegerBody {
    // Only the bounded reduction resumes PHP after the loop. Its helper
    // arguments are the limit and accumulator, both guarded as raw values.
    pub reduction_index: Option<String>,
    pub closure: Option<Closure>,
    pub public_static: bool,
    pub effects: Effects,
    pub strings: std::collections::BTreeSet<usize>,
    // A parameter may be read as a long only on proven integer paths.
    // A mixed array_param is passed as a raw zval and guarded at entry.
    pub mixed: std::collections::BTreeSet<usize>,
    pub nullable: std::collections::BTreeSet<usize>,
    pub array_param: Option<usize>,
    pub tables: std::collections::BTreeSet<usize>,
    pub slots: usize,
    pub steps: Vec<Step>,
    pub result: RegionResult,
}

impl Kernel {
    pub fn integer(&self) -> Option<&IntegerBody> {
        match &self.body {
            Body::Integer(body) => Some(body),
            Body::Json(_) | Body::JsonResponse { .. } => None,
        }
    }

    // A direct scalar call still enters PHP before crossing into C. Count
    // lowered operations, but never discard an entry that removes PHP calls.
    pub fn small_scalar(&self) -> bool {
        self.integer().is_some_and(|body| {
            let effects = &body.effects;
            effects.inlined_functions == 0
                && effects.inlined_methods == 0
                && effects.inlined_static_calls == 0
                && effects.bindings.is_empty()
                && !effects.uses_intdiv
                && body.steps.len() <= 4
                && body
                    .steps
                    .iter()
                    .all(|step| matches!(step, Step::Binary { .. } | Step::ReadString { .. }))
        })
    }

    pub fn has_loop(&self) -> bool {
        self.integer().is_none_or(|body| body.effects.iterates)
    }

    // Keep the compact expression wrapper and inspect format for simple leaves.
    // The mapping matters for reverse($x,$y) and square($x,$unused).
    pub fn leaf(&self) -> Option<(Op, [usize; 2])> {
        let body = self.integer()?;
        match body.steps.as_slice() {
            [
                Step::Binary {
                    dest,
                    op,
                    args: [Value::Slot(a), Value::Slot(b)],
                },
            ] if self.params.len() == 2
                && *a < 2
                && *b < 2
                && body.result == RegionResult::Integer(Value::Slot(*dest)) =>
            {
                Some((*op, [*a, *b]))
            }
            _ => None,
        }
    }
}

pub struct Program {
    pub source: String,
    pub has_payload: bool,
    pub helper_namespace: String,
    pub native: Vec<Kernel>,
}

mod cfg;

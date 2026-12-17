use std::ops::Range;

// Parameters occupy the first slots in declaration
// order. Locals and intermediate results never alias variables outside the call.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Value {
    Slot(usize),
    Literal(i64),
}

#[derive(Clone, Copy)]
pub enum Op {
    Add,
    Sub,
    Mul,
    And,
    IntDiv,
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
    Array,
    StdClass,
}

pub enum Step {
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
        kind: RowKind,
        body: Vec<Step>,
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

pub struct Kernel {
    pub name: String,
    pub line: usize,
    pub params: Vec<String>,
    // Only the foreach source is a HashTable. All other slots are integers.
    pub array_param: Option<usize>,
    pub slots: usize,
    pub steps: Vec<Step>,
    pub result: Value,
    // Original expression for a leaf, or whole body for a larger region.
    pub on_overflow: Range<usize>,
}

impl Kernel {
    pub fn has_loop(&self) -> bool {
        self.steps
            .iter()
            .any(|step| matches!(step, Step::Loop { .. } | Step::Each { .. }))
    }

    // Keep the compact expression wrapper and inspect format for simple leaves.
    // The mapping matters for reverse($x,$y) and square($x,$unused).
    pub fn leaf(&self) -> Option<(Op, [usize; 2])> {
        match self.steps.as_slice() {
            [
                Step::Binary {
                    dest,
                    op,
                    args: [Value::Slot(a), Value::Slot(b)],
                },
            ] if self.params.len() == 2
                && *a < 2
                && *b < 2
                && self.result == Value::Slot(*dest) =>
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

use std::ops::Range;

// All values here are PHP ints, with the width of the target's zend_long.
#[derive(Clone, Copy)]
pub enum Param {
    First,
    Second,
}

pub enum CheckedOp {
    Add,
    Sub,
    Mul,
}

pub struct Kernel {
    pub name: String,
    pub line: usize,
    pub params: [String; 2],
    pub op: CheckedOp,
    pub inputs: [Param; 2],
    // On overflow Zend evaluates these original expression bytes exactly once.
    pub on_overflow: Range<usize>,
}

impl Kernel {
    pub fn arguments(&self) -> [&str; 2] {
        self.inputs.map(|param| match param {
            Param::First => self.params[0].as_str(),
            Param::Second => self.params[1].as_str(),
        })
    }
}

pub struct Program {
    pub source: String,
    pub has_payload: bool,
    pub helper_namespace: String,
    pub native: Vec<Kernel>,
}

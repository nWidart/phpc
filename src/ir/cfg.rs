//! Control flow for one IntegerBody after the wrapper's entry guards.
//!
//! The graph borrows straight-line steps. Checked operations end a block and
//! define their result only on success. Failure discards private state and
//! replays the original PHP body. All checks stay in the graph.
//!
//! The verifier checks definite assignment and whole-body replay safety
//! under the parser and runtime contracts for PHP types and aliasing.
//! Row/key and output storage remain implicit as in Step. Nested loops, arbitrary
//! jumps, exception handlers and JSON plans are outside this representation.
//! The test-only SSA overlay names live values across joins and loop back
//! edges. Its signed intervals describe reachable values after successful
//! checks. They do not authorize guard removal. For a bounded reduction,
//! the entire graph describes just the loop. The parser proves the live
//! inputs and the wrapper publishes the sum and final index on success.

use super::{Comparison, IntegerBody, Op, RegionResult, RowKind, Step, Value};
use std::collections::BTreeMap;

mod effects;
#[cfg(test)]
mod ssa;
#[cfg(test)]
mod tests;
mod verify;

type Id = usize;

#[derive(Clone, Copy)]
enum Instruction<'a> {
    Step(&'a Step),
    Initialize(usize, #[cfg_attr(not(test), allow(dead_code))] i64),
    Increment(usize),
    Interrupt,
    Row(RowKind),
    // Synthetic negative controls only. No PHP step lowers to this.
    #[cfg_attr(not(test), allow(dead_code))]
    Barrier(effects::Barrier),
}

enum End<'a> {
    Open,
    Jump(Id),
    Branch(Comparison, [Value; 2], Id, Id),
    Next {
        array: usize,
        #[cfg_attr(not(test), allow(dead_code))]
        keyed: bool,
        row: Id,
        done: Id,
    },
    Check {
        operation: Instruction<'a>,
        success: Id,
        failure: Id,
    },
    Return(RegionResult),
    Replay,
}

struct Block<'a> {
    operations: Vec<Instruction<'a>>,
    end: End<'a>,
}

#[derive(Clone, Copy)]
struct BackEdge {
    header: Id,
    counter: Option<usize>,
}

impl BackEdge {
    fn connect(self, block: &mut Block<'_>) {
        if let Some(index) = self.counter {
            block.operations.push(Instruction::Increment(index));
        }
        block.end = End::Jump(self.header);
    }
}

#[derive(Default)]
struct Graph<'a> {
    blocks: Vec<Block<'a>>,
    // Inlined callees have their own result slots and continuation labels.
    joins: BTreeMap<usize, Id>,
    replay: Option<Id>,
}

#[derive(Debug, PartialEq, Eq)]
enum Error {
    InvalidJoin(usize),
    OutsideLoop,
    NestedLoop,
    BadTarget(Id),
    DeadStep,
    Unreachable(Id),
    Unterminated(Id),
    BadSlot(usize),
    Undefined(usize),
    InvalidEdge(Id, Id),
    #[cfg(test)]
    InvalidInputs(Id),
    InvalidUse(Id),
    InvalidCheck(Id),
    UnsafeReplay(Id, effects::Barrier),
    UnsupportedEffect(Id, effects::Barrier),
}

type Result<T> = std::result::Result<T, Error>;

impl IntegerBody {
    pub fn verify_replay(&self, parameters: usize) -> Option<()> {
        Graph::lower(self, parameters).is_ok().then_some(())
    }
}

impl<'a> Graph<'a> {
    fn lower(body: &'a IntegerBody, parameters: usize) -> Result<Self> {
        let mut graph = Self::default();
        let entry = graph.block();
        if let Some(last) = graph.sequence(entry, &body.steps, None)? {
            graph.blocks[last].end = End::Return(body.result);
        }
        if let Some((&dest, _)) = graph.joins.first_key_value() {
            return Err(Error::InvalidJoin(dest));
        }
        graph.verify(body, parameters)?;
        Ok(graph)
    }

    fn block(&mut self) -> Id {
        let id = self.blocks.len();
        self.blocks.push(Block {
            operations: Vec::new(),
            end: End::Open,
        });
        id
    }

    fn replay(&mut self) -> Id {
        if let Some(id) = self.replay {
            return id;
        }
        let id = self.block();
        self.blocks[id].end = End::Replay;
        self.replay = Some(id);
        id
    }

    fn check(&mut self, from: Id, operation: Instruction<'a>) -> Id {
        let success = self.block();
        let failure = self.replay();
        self.blocks[from].end = End::Check {
            operation,
            success,
            failure,
        };
        success
    }

    fn loop_body(&mut self, poll: Id, body: &'a [Step], back: BackEdge) -> Result<()> {
        let first = self.check(poll, Instruction::Interrupt);
        if let Some(last) = self.sequence(first, body, Some(back))? {
            back.connect(&mut self.blocks[last]);
        }
        Ok(())
    }

    // Only the open tail can fall through. A later Join can restart the
    // sequence even when every arm of a branch has already returned.
    fn sequence(
        &mut self,
        start: Id,
        steps: &'a [Step],
        back: Option<BackEdge>,
    ) -> Result<Option<Id>> {
        let mut tail = Some(start);
        for step in steps {
            if let Step::Join { dest } = step {
                let join = self.joins.remove(dest).ok_or(Error::InvalidJoin(*dest))?;
                if let Some(id) = tail {
                    self.blocks[id].end = End::Jump(join);
                }
                self.blocks[join].operations.push(Instruction::Step(step));
                tail = Some(join);
                continue;
            }
            let id = tail.take().ok_or(Error::DeadStep)?;
            tail = match *step {
                Step::Exit { dest, .. } => {
                    let join = if let Some(&join) = self.joins.get(&dest) {
                        join
                    } else {
                        let join = self.block();
                        self.joins.insert(dest, join);
                        join
                    };
                    self.blocks[id].operations.push(Instruction::Step(step));
                    self.blocks[id].end = End::Jump(join);
                    None
                }
                Step::Continue => {
                    back.ok_or(Error::OutsideLoop)?
                        .connect(&mut self.blocks[id]);
                    None
                }
                Step::Branch {
                    comparison,
                    args,
                    ref yes,
                    ref no,
                } => {
                    let left = self.block();
                    let right = self.block();
                    self.blocks[id].end = End::Branch(comparison, args, left, right);
                    let a = self.sequence(left, yes, back)?;
                    let b = self.sequence(right, no, back)?;
                    if let (Some(a), Some(b)) = (a, b) {
                        let join = self.block();
                        self.blocks[a].end = End::Jump(join);
                        self.blocks[b].end = End::Jump(join);
                        Some(join)
                    } else {
                        a.or(b)
                    }
                }
                Step::Loop {
                    index,
                    start,
                    limit,
                    inclusive,
                    ref body,
                } => {
                    if back.is_some() {
                        return Err(Error::NestedLoop);
                    }
                    let init = if inclusive {
                        let init = self.block();
                        let failure = self.replay();
                        self.blocks[id].end = End::Branch(
                            Comparison::Equal,
                            [Value::Slot(limit), Value::Literal(i64::MAX)],
                            failure,
                            init,
                        );
                        init
                    } else {
                        id
                    };
                    self.blocks[init]
                        .operations
                        .push(Instruction::Initialize(index, start));
                    let header = self.block();
                    let poll = self.block();
                    let done = self.block();
                    self.blocks[init].end = End::Jump(header);
                    let cmp = if inclusive {
                        Comparison::LessEqual
                    } else {
                        Comparison::Less
                    };
                    self.blocks[header].end =
                        End::Branch(cmp, [Value::Slot(index), Value::Slot(limit)], poll, done);
                    self.loop_body(
                        poll,
                        body,
                        BackEdge {
                            header,
                            counter: Some(index),
                        },
                    )?;
                    Some(done)
                }
                Step::Each {
                    array,
                    keyed,
                    kind,
                    ref body,
                } => {
                    if back.is_some() {
                        return Err(Error::NestedLoop);
                    }
                    let header = self.block();
                    let row = self.block();
                    let done = self.block();
                    self.blocks[id].end = End::Jump(header);
                    self.blocks[header].end = End::Next {
                        array,
                        keyed,
                        row,
                        done,
                    };
                    let poll = self.check(row, Instruction::Row(kind));
                    self.loop_body(
                        poll,
                        body,
                        BackEdge {
                            header,
                            counter: None,
                        },
                    )?;
                    Some(done)
                }
                Step::Binary {
                    op: Op::Add | Op::Sub | Op::Mul | Op::IntDiv | Op::Rem,
                    ..
                }
                | Step::Strings { .. }
                | Step::ReadString {
                    offset: Some(_), ..
                }
                | Step::FirstByte { .. }
                | Step::Property { .. }
                | Step::Field { .. }
                | Step::Table { .. }
                | Step::Constant { .. }
                | Step::Lookup { .. }
                | Step::Append(_) => Some(self.check(id, Instruction::Step(step))),
                Step::Set { .. }
                | Step::Binary { op: Op::And, .. }
                | Step::ReadString { offset: None, .. }
                | Step::NextTable { .. }
                | Step::StoreIndex { .. }
                | Step::StoreKey(_) => {
                    self.blocks[id].operations.push(Instruction::Step(step));
                    Some(id)
                }
                Step::Join { .. } => unreachable!(),
            };
        }
        Ok(tail)
    }
}

use super::{End, Error, Graph, Instruction, Result};
use crate::ir::{
    ArrayKey, Comparison, ConstantName, IntegerBody, RegionResult, RowKind, Step, Value,
};
use std::collections::{BTreeSet, VecDeque};

// A mixed value's tag can be available before its integer payload is.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Fact {
    Slot(usize),
    Tag(usize),
}

type Facts = BTreeSet<Fact>;

fn require(facts: &Facts, value: Value) -> Result<()> {
    let (fact, slot) = match value {
        Value::Literal(_) => return Ok(()),
        Value::Slot(i) => (Fact::Slot(i), i),
        Value::NonInt(i) => (Fact::Tag(i), i),
    };
    facts
        .contains(&fact)
        .then_some(())
        .ok_or(Error::Undefined(slot))
}

impl Instruction<'_> {
    fn apply(self, facts: &mut Facts, slots: usize) -> Result<()> {
        let dest = match self {
            Self::Initialize(index, _) => index,
            Self::Increment(index) => {
                require(facts, Value::Slot(index))?;
                index
            }
            Self::Interrupt => return Ok(()),
            Self::Row(RowKind::Integer { slot }) => slot,
            Self::Row(RowKind::Tested { slot }) => {
                if slot >= slots {
                    return Err(Error::BadSlot(slot));
                }
                facts.remove(&Fact::Slot(slot));
                facts.insert(Fact::Tag(slot));
                return Ok(());
            }
            Self::Row(_) => return Ok(()),
            Self::Step(step) => match *step {
                Step::Set { dest, value } | Step::Exit { dest, value } => {
                    require(facts, value)?;
                    dest
                }
                Step::Join { dest } => return require(facts, Value::Slot(dest)),
                Step::Binary { dest, args, .. } => {
                    for arg in args {
                        require(facts, arg)?;
                    }
                    dest
                }
                Step::ReadString {
                    dest,
                    source,
                    offset,
                } => {
                    require(facts, Value::Slot(source))?;
                    if let Some(value) = offset {
                        require(facts, value)?;
                    }
                    dest
                }
                Step::Lookup {
                    dest,
                    array,
                    ref key,
                    ..
                } => {
                    require(facts, Value::Slot(array))?;
                    match *key {
                        ArrayKey::Literal(_) => {}
                        ArrayKey::StringParam(i) => require(facts, Value::Slot(i))?,
                        ArrayKey::Index(value) => require(facts, value)?,
                    }
                    dest
                }
                Step::Constant { dest, ref name, .. } => {
                    if let ConstantName::Parameter(i) = *name {
                        require(facts, Value::Slot(i))?;
                    }
                    dest
                }
                Step::StoreIndex { index, value } => {
                    require(facts, index)?;
                    return require(facts, value);
                }
                Step::Append(value) | Step::StoreKey(value) => return require(facts, value),
                Step::FirstByte { dest }
                | Step::Field { dest, .. }
                | Step::Property { dest, .. }
                | Step::NextTable { dest }
                | Step::Table { dest, .. } => dest,
                Step::Branch { .. } | Step::Continue | Step::Each { .. } | Step::Loop { .. } => {
                    unreachable!("control flow is represented by block terminators")
                }
            },
        };
        if dest >= slots {
            return Err(Error::BadSlot(dest));
        }
        facts.insert(Fact::Slot(dest));
        Ok(())
    }
}

impl Graph<'_> {
    // The first incoming edge seeds each block. Further edges can only
    // remove facts, so revisit successors whenever an intersection shrinks.
    pub(super) fn verify(&self, body: &IntegerBody, parameters: usize) -> Result<()> {
        if parameters > body.slots {
            return Err(Error::BadSlot(body.slots));
        }
        let mut incoming = vec![None; self.blocks.len()];
        let mut queue = VecDeque::from([0]);
        incoming[0] = Some(
            (0..parameters)
                .map(|i| {
                    if Some(i) != body.array_param
                        && (body.mixed.contains(&i) || body.nullable.contains(&i))
                    {
                        Fact::Tag(i)
                    } else {
                        Fact::Slot(i)
                    }
                })
                .collect::<Facts>(),
        );
        while let Some(id) = queue.pop_front() {
            let mut facts = incoming[id].clone().unwrap();
            let mut visit = |target, outgoing: &Facts| -> Result<()> {
                let entry = incoming.get_mut(target).ok_or(Error::BadTarget(target))?;
                if let Some(known) = entry {
                    let before = known.len();
                    known.retain(|fact| outgoing.contains(fact));
                    if known.len() == before {
                        return Ok(());
                    }
                } else {
                    *entry = Some(outgoing.clone());
                }
                queue.push_back(target);
                Ok(())
            };
            let block = &self.blocks[id];
            for operation in &block.operations {
                operation.apply(&mut facts, body.slots)?;
            }
            match block.end {
                End::Open => return Err(Error::Unterminated(id)),
                End::Jump(next) => visit(next, &facts)?,
                End::Next {
                    array, row, done, ..
                } => {
                    require(&facts, Value::Slot(array))?;
                    visit(row, &facts)?;
                    visit(done, &facts)?;
                }
                End::Check {
                    operation,
                    success,
                    failure,
                } => {
                    visit(failure, &facts)?;
                    operation.apply(&mut facts, body.slots)?;
                    visit(success, &facts)?;
                }
                End::Branch(cmp, args, yes, no) => {
                    for arg in args {
                        require(&facts, arg)?;
                    }
                    // Both is_int and nullable checks use this tag comparison.
                    if let [Value::NonInt(i), Value::Literal(1)] = args
                        && matches!(cmp, Comparison::Equal | Comparison::NotEqual)
                    {
                        let (int, other) = if matches!(cmp, Comparison::Equal) {
                            (no, yes)
                        } else {
                            (yes, no)
                        };
                        visit(other, &facts)?;
                        facts.insert(Fact::Slot(i));
                        visit(int, &facts)?;
                    } else {
                        visit(yes, &facts)?;
                        visit(no, &facts)?;
                    }
                }
                End::Return(RegionResult::Integer(value)) => require(&facts, value)?,
                End::Return(RegionResult::Array) | End::Replay => {}
            }
        }
        if let Some(id) = incoming.iter().position(Option::is_none) {
            return Err(Error::Unreachable(id));
        }
        Ok(())
    }
}

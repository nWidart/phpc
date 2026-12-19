use super::{End, Error, Graph, Id, Instruction, Result};
use crate::ir::{
    ArrayKey, Comparison, ConstantName, IntegerBody, RegionResult, RowKind, Step, Value,
};
use std::collections::{BTreeSet, VecDeque};

// A mixed value's tag can be available before its integer payload is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub(super) enum Fact {
    Slot(usize),
    Tag(usize),
}

impl Fact {
    pub(super) fn index(self) -> usize {
        match self {
            Self::Slot(i) | Self::Tag(i) => i,
        }
    }

    pub(super) fn parameter(body: &IntegerBody, i: usize) -> Self {
        if Some(i) != body.array_param && (body.mixed.contains(&i) || body.nullable.contains(&i)) {
            Self::Tag(i)
        } else {
            Self::Slot(i)
        }
    }

    pub(super) fn read(value: Value) -> Option<Self> {
        match value {
            Value::Literal(_) => None,
            Value::Slot(i) => Some(Self::Slot(i)),
            Value::NonInt(i) => Some(Self::Tag(i)),
        }
    }
}

type Facts = BTreeSet<Fact>;

fn require(facts: &Facts, reads: impl IntoIterator<Item = Fact>) -> Result<()> {
    for fact in reads {
        if !facts.contains(&fact) {
            return Err(Error::Undefined(fact.index()));
        }
    }
    Ok(())
}

fn define(facts: &mut Facts, write: Option<Fact>, slots: usize) -> Result<()> {
    if let Some(fact) = write {
        if fact.index() >= slots {
            return Err(Error::BadSlot(fact.index()));
        }
        if let Fact::Tag(slot) = fact {
            facts.remove(&Fact::Slot(slot));
        }
        facts.insert(fact);
    }
    Ok(())
}

// The definite assignment and SSA passes share the same operand inventory.
impl Instruction<'_> {
    pub(super) fn access(self) -> (Vec<Fact>, Option<Fact>) {
        let mut reads = Vec::new();
        let mut read = |value| reads.extend(Fact::read(value));
        let dest = match self {
            Self::Initialize(index, _) => index,
            Self::Increment(index) => {
                read(Value::Slot(index));
                index
            }
            Self::Row(RowKind::Integer { slot }) => slot,
            Self::Row(RowKind::Tested { slot }) => return (reads, Some(Fact::Tag(slot))),
            Self::Barrier(_) | Self::Interrupt | Self::Row(_) => return (reads, None),
            Self::Step(step) => match *step {
                Step::Set { dest, value } | Step::Exit { dest, value } => {
                    read(value);
                    dest
                }
                Step::Join { .. } => return (reads, None),
                Step::Binary { dest, args, .. } => {
                    args.into_iter().for_each(read);
                    dest
                }
                Step::Strings { dest, ref args, .. } => {
                    for arg in args {
                        if let crate::ir::Text::Param(i) = arg {
                            read(Value::Slot(*i));
                        }
                    }
                    dest
                }
                Step::ReadString {
                    dest,
                    source,
                    offset,
                } => {
                    read(Value::Slot(source));
                    if let Some(value) = offset {
                        read(value);
                    }
                    dest
                }
                Step::Lookup {
                    dest,
                    array,
                    ref key,
                    ..
                } => {
                    read(Value::Slot(array));
                    match *key {
                        ArrayKey::Literal(_) => {}
                        ArrayKey::StringParam(i) => read(Value::Slot(i)),
                        ArrayKey::Index(value) => read(value),
                    }
                    dest
                }
                Step::Constant { dest, ref name, .. } => {
                    if let ConstantName::Parameter(i) = *name {
                        read(Value::Slot(i));
                    }
                    dest
                }
                Step::StoreIndex { index, value } => {
                    read(index);
                    read(value);
                    return (reads, None);
                }
                Step::Append(value) | Step::StoreKey(value) => {
                    read(value);
                    return (reads, None);
                }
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
        (reads, Some(Fact::Slot(dest)))
    }
}

impl End<'_> {
    pub(super) fn reads(&self) -> Vec<Fact> {
        match *self {
            Self::Next { array, .. } => vec![Fact::Slot(array)],
            Self::Check { operation, .. } => operation.access().0,
            Self::Branch(_, args, ..) => args.into_iter().filter_map(Fact::read).collect(),
            Self::Return(RegionResult::Integer(value)) => Fact::read(value).into_iter().collect(),
            Self::Return(RegionResult::Array) | Self::Replay | Self::Jump(_) | Self::Open => vec![],
        }
    }

    // Only the success edge defines a checked result. A tag test similarly
    // exposes a payload only along its integer edge.
    pub(super) fn edges(&self) -> Vec<(Id, Option<Fact>)> {
        match *self {
            Self::Jump(next) => vec![(next, None)],
            Self::Next { row, done, .. } => vec![(row, None), (done, None)],
            Self::Check {
                operation,
                success,
                failure,
            } => {
                vec![(failure, None), (success, operation.access().1)]
            }
            Self::Branch(cmp, [Value::NonInt(i), Value::Literal(1)], yes, no)
                if matches!(cmp, Comparison::Equal | Comparison::NotEqual) =>
            {
                let (int, other) = if matches!(cmp, Comparison::Equal) {
                    (no, yes)
                } else {
                    (yes, no)
                };
                vec![(other, None), (int, Some(Fact::Slot(i)))]
            }
            Self::Branch(_, _, yes, no) => vec![(yes, None), (no, None)],
            Self::Open | Self::Return(_) | Self::Replay => vec![],
        }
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
                .map(|i| Fact::parameter(body, i))
                .collect::<Facts>(),
        );
        while let Some(id) = queue.pop_front() {
            let mut facts = incoming[id].clone().unwrap();
            let block = &self.blocks[id];
            for operation in &block.operations {
                // Join verifies the inlined result contract, but the label
                // itself does not consume a value or make it live in SSA.
                if let Instruction::Step(Step::Join { dest }) = operation {
                    require(&facts, [Fact::Slot(*dest)])?;
                }
                let (reads, write) = operation.access();
                require(&facts, reads)?;
                define(&mut facts, write, body.slots)?;
            }
            if matches!(block.end, End::Open) {
                return Err(Error::Unterminated(id));
            }
            require(&facts, block.end.reads())?;
            for (target, write) in block.end.edges() {
                let mut outgoing = facts.clone();
                define(&mut outgoing, write, body.slots)?;
                let entry = incoming.get_mut(target).ok_or(Error::BadTarget(target))?;
                if let Some(known) = entry {
                    let before = known.len();
                    known.retain(|fact| outgoing.contains(fact));
                    if known.len() == before {
                        continue;
                    }
                } else {
                    *entry = Some(outgoing);
                }
                queue.push_back(target);
            }
        }
        if let Some(id) = incoming.iter().position(Option::is_none) {
            return Err(Error::Unreachable(id));
        }
        self.verify_effects()
    }
}

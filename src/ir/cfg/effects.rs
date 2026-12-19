//! Restart the original body only if *every* path to the edge has kept
//! all changes private. A check declines before calling PHP, delivering
//! an interrupt or issuing a diagnostic. Its failure is still silent.

use super::{End, Error, Graph, Id, Instruction, Op, Result, Step};
use std::collections::{BTreeMap, VecDeque};

#[cfg(test)]
mod tests;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[cfg_attr(not(test), allow(dead_code))]
pub(super) enum Barrier {
    VisibleWrite,
    DynamicCall,
    Hook,
    Diagnostic,
    Unknown,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Effect {
    Local,
    Read,
    GuardedRead,
    CheckedArithmetic,
    InterruptPoll,
    PrivateWrite,
    CheckedAppend,
    Observable(Barrier),
}

impl Instruction<'_> {
    fn effect(self) -> Effect {
        use Effect::*;
        match self {
            Self::Initialize(..) | Self::Increment(_) => Local,
            Self::Row(_) => GuardedRead,
            Self::Interrupt => InterruptPoll,
            Self::Barrier(reason) => Observable(reason),
            Self::Step(step) => match step {
                Step::Set { .. }
                | Step::Exit { .. }
                | Step::Join { .. }
                | Step::Binary { op: Op::And, .. } => Local,
                Step::Binary {
                    op: Op::Add | Op::Sub | Op::Mul | Op::IntDiv | Op::Rem,
                    ..
                } => CheckedArithmetic,
                Step::Strings { .. } | Step::ReadString { offset: None, .. } => Read,
                Step::ReadString {
                    offset: Some(_), ..
                }
                | Step::FirstByte { .. }
                | Step::Property { .. }
                | Step::Table { .. }
                | Step::Field { .. }
                | Step::Constant { .. }
                | Step::Lookup { .. } => GuardedRead,
                Step::StoreIndex { .. } | Step::StoreKey(_) | Step::NextTable { .. } => {
                    PrivateWrite
                }
                Step::Append(_) => CheckedAppend,
                Step::Branch { .. } | Step::Continue | Step::Each { .. } | Step::Loop { .. } => {
                    unreachable!("control flow is represented by block terminators")
                }
            },
        }
    }
}

impl Effect {
    // An unsupported operation may have already run user code even if it
    // reports failure. Neither outcome grants permission to restart.
    fn verify(self, id: Id, checked: bool) -> Result<Option<Barrier>> {
        use Effect::*;
        match self {
            Observable(reason) => Ok(Some(reason)),
            Local | Read | PrivateWrite if !checked => Ok(None),
            GuardedRead | CheckedArithmetic | InterruptPoll | CheckedAppend if checked => Ok(None),
            _ => Err(Error::InvalidCheck(id)),
        }
    }
}

impl End<'_> {
    fn effect(&self) -> Option<Effect> {
        match *self {
            Self::Jump(_) | Self::Branch(..) => Some(Effect::Local),
            // The cursor is private and the array has passed its guard.
            Self::Next { .. } => Some(Effect::Read),
            Self::Check { operation, .. } => Some(operation.effect()),
            // Only Return publishes the result. Neither exit has successors.
            Self::Return(_) | Self::Replay => None,
            Self::Open => unreachable!("verified blocks have terminators"),
        }
    }
}

#[derive(Default)]
struct ReplaySafety {
    // None means safe. A blocked edge retains one witness for diagnosis.
    edges: BTreeMap<(Id, Id), Option<Barrier>>,
    unsupported: Option<(Id, Barrier)>,
}

impl Graph<'_> {
    // Definite assignment has already checked reachability and targets.
    // Seed all observable actions, then propagate them through joins and
    // back edges. Each edge can change from safe to blocked only once.
    fn replay_safety(&self) -> Result<ReplaySafety> {
        let mut safety = ReplaySafety::default();
        let mut pending = VecDeque::new();
        for (id, block) in self.blocks.iter().enumerate() {
            let mut barrier = None;
            for op in &block.operations {
                barrier = barrier.or(op.effect().verify(id, false)?);
            }
            if let End::Check { failure, .. } = block.end
                && (Some(failure) != self.replay
                    || !matches!(self.blocks[failure].end, End::Replay))
            {
                return Err(Error::InvalidEdge(id, failure));
            }
            if let Some(effect) = block.end.effect() {
                barrier = barrier.or(effect.verify(id, matches!(block.end, End::Check { .. }))?);
            }
            let replay = matches!(block.end, End::Replay);
            if replay != (Some(id) == self.replay) || (replay && !block.operations.is_empty()) {
                return Err(Error::InvalidUse(id));
            }
            if let Some(reason) = barrier {
                safety.unsupported.get_or_insert((id, reason));
                pending.push_back((id, reason));
            }
            for (to, _) in block.end.edges() {
                safety.edges.insert((id, to), None);
            }
        }
        while let Some((id, reason)) = pending.pop_front() {
            for (to, _) in self.blocks[id].end.edges() {
                let edge = safety.edges.get_mut(&(id, to)).unwrap();
                if edge.is_none() {
                    *edge = Some(reason);
                    pending.push_back((to, reason));
                }
            }
        }
        Ok(safety)
    }

    pub(super) fn verify_effects(&self) -> Result<()> {
        let safety = self.replay_safety()?;
        for ((from, to), barrier) in safety.edges {
            if Some(to) == self.replay
                && let Some(reason) = barrier
            {
                return Err(Error::UnsafeReplay(from, reason));
            }
        }
        if let Some((id, reason)) = safety.unsupported {
            return Err(Error::UnsupportedEffect(id, reason));
        }
        Ok(())
    }
}

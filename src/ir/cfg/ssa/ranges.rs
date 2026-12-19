//! Forward intervals for the test-only SSA overlay. Each block snapshot
//! describes its visible definitions just before the terminator. A missing
//! snapshot means unreachable. An unknown integer spans the full signed range.
//!
//! A checked result describes only successful executions. Even a bounded
//! result can have an overflowing input. Keep every failure edge, including
//! interrupt polls, and discard all facts at replay. Ranges say nothing about
//! effects, aliasing, or whether restarting PHP is safe after a partial run.
//!
//! We track tag bits separately from payloads. Loads from rows, objects,
//! tables, arrays and constants get no schema or value assumptions. There is
//! no relational domain, interior exclusion, or trip-count analysis here.

use super::super::{Comparison, Instruction, Op, Step, Value};
use super::{End, Fact, Graph, Id, Name, Names, Ssa};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

mod tests;

const MIN: i128 = i64::MIN as i128;
const MAX: i128 = i64::MAX as i128;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Interval(pub(super) i128, pub(super) i128);

impl Interval {
    const ANY: Self = Self(MIN, MAX);

    fn point(n: i64) -> Self {
        Self(n.into(), n.into())
    }

    fn unknown(fact: Fact) -> Self {
        match fact {
            Fact::Slot(_) => Self::ANY,
            Fact::Tag(_) => Self(0, 1),
        }
    }

    fn intersect(self, Self(lo, hi): Self) -> Option<Self> {
        let result = Self(self.0.max(lo), self.1.min(hi));
        (result.0 <= result.1).then_some(result)
    }

    fn join(self, other: Self, widen: bool) -> Self {
        let mut result = Self(self.0.min(other.0), self.1.max(other.1));
        if widen {
            if result.0 < self.0 {
                result.0 = MIN;
            }
            if result.1 > self.1 {
                result.1 = MAX;
            }
        }
        result
    }

    fn exclude(self, other: Self) -> Option<Self> {
        if other.0 != other.1 {
            return Some(self);
        }
        self.intersect(Self(
            self.0 + i128::from(self.0 == other.0),
            self.1 - i128::from(self.1 == other.0),
        ))
    }

    // All endpoints fit i64. Compute in i128 before intersecting with the
    // successful result domain, even for MIN * MIN and MIN / -1.
    fn binary(self, op: Op, Self(c, d): Self) -> Option<Self> {
        let Self(a, b) = self;
        let corners =
            |values: [i128; 4]| Self(*values.iter().min().unwrap(), *values.iter().max().unwrap());
        let result = match op {
            Op::Add => Self(a + c, b + d),
            Op::Sub => Self(a - d, b - c),
            Op::Mul => corners([a * c, a * d, b * c, b * d]),
            Op::Rem if c == 0 && d == 0 => return None,
            Op::Rem if a == b && c == d => Self(a % c, a % c),
            Op::Rem => {
                let limit = c.abs().max(d.abs()) - 1;
                Self(a.min(0).max(-limit), b.max(0).min(limit))
            }
            Op::IntDiv => {
                // Division is monotone in each operand on either side of zero.
                [(c, d.min(-1)), (c.max(1), d)]
                    .into_iter()
                    .filter(|(lo, hi)| lo <= hi)
                    .map(|(lo, hi)| corners([a / lo, a / hi, b / lo, b / hi]))
                    .reduce(|x, y| x.join(y, false))?
            }
            Op::And if a == b && c == d => Self(a & c, a & c),
            Op::And if a >= 0 && c >= 0 => Self(0, b.min(d)),
            Op::And if a >= 0 => Self(0, b),
            Op::And if c >= 0 => Self(0, d),
            Op::And => Self::ANY,
        };
        result.intersect(Self::ANY)
    }
}

#[derive(Clone, Default)]
struct State(BTreeMap<Name, Interval>);

impl State {
    fn read(&self, uses: &Names, value: Value) -> Interval {
        match value {
            Value::Literal(n) => Interval::point(n),
            Value::Slot(i) => self.0[&uses[&Fact::Slot(i)]],
            Value::NonInt(i) => self.0[&uses[&Fact::Tag(i)]],
        }
    }

    fn assume(
        &mut self,
        uses: &Names,
        [x, y]: [Value; 2],
        cmp: Comparison,
        taken: bool,
    ) -> Option<()> {
        use Comparison::*;
        if x == y {
            return (taken == matches!(cmp, Equal | LessEqual | GreaterEqual)).then_some(());
        }
        let a = self.read(uses, x);
        let b = self.read(uses, y);
        let less = |a: Interval, b: Interval, gap| {
            Some((
                a.intersect(Interval(MIN, b.1 - gap))?,
                b.intersect(Interval(a.0 + gap, MAX))?,
            ))
        };
        let (left, right) = match (cmp, taken) {
            (Less, true) | (GreaterEqual, false) => less(a, b, 1)?,
            (LessEqual, true) | (Greater, false) => less(a, b, 0)?,
            (Greater, true) | (LessEqual, false) => {
                let (r, l) = less(b, a, 1)?;
                (l, r)
            }
            (GreaterEqual, true) | (Less, false) => {
                let (r, l) = less(b, a, 0)?;
                (l, r)
            }
            (Equal, true) | (NotEqual, false) => {
                let common = a.intersect(b)?;
                (common, common)
            }
            (NotEqual, true) | (Equal, false) => (a.exclude(b)?, b.exclude(a)?),
        };
        for (value, range) in [(x, left), (y, right)] {
            if let Some(fact) = Fact::read(value) {
                self.0.insert(uses[&fact], range);
            }
        }
        Some(())
    }

    fn result(&self, uses: &Names, op: Instruction<'_>, dest: Fact) -> Option<Interval> {
        let read = |value| self.read(uses, value);
        Some(match op {
            Instruction::Initialize(_, start) => Interval::point(start),
            Instruction::Increment(i) => {
                // The parser protects the counter and the inclusive MAX
                // guard precedes the loop. Never infer a new check here.
                let Interval(lo, hi) = read(Value::Slot(i));
                if hi == MAX {
                    Interval::ANY
                } else {
                    Interval(lo + 1, hi + 1)
                }
            }
            Instruction::Step(Step::Set { value, .. } | Step::Exit { value, .. }) => read(*value),
            Instruction::Step(Step::Binary { op, args, .. }) => {
                let [a, b] = args.map(read);
                return a.binary(*op, b);
            }
            Instruction::Step(Step::ReadString { offset: None, .. }) => Interval(0, MAX),
            Instruction::Step(
                Step::FirstByte { .. }
                | Step::ReadString {
                    offset: Some(_), ..
                },
            ) => Interval(0, 255),
            _ => Interval::unknown(dest),
        })
    }

    // Only names available on every incoming path survive.
    fn merge(&mut self, incoming: &Self, widen: bool) -> bool {
        let mut changed = false;
        self.0.retain(|name, old| {
            let Some(&next) = incoming.0.get(name) else {
                changed = true;
                return false;
            };
            let joined = old.join(next, widen);
            changed |= joined != *old;
            *old = joined;
            true
        });
        changed
    }
}

pub(super) struct Ranges {
    before_end: Vec<Option<State>>,
    pub(super) edges: BTreeSet<(Id, Id)>,
}

impl Ranges {
    pub(super) fn at(&self, id: Id) -> Option<&BTreeMap<Name, Interval>> {
        self.before_end[id].as_ref().map(|state| &state.0)
    }
}

impl Ssa {
    pub(super) fn ranges(&self, graph: &Graph<'_>) -> Ranges {
        let mut entries = vec![None; self.blocks.len()];
        let mut ranges = Ranges {
            before_end: entries.clone(),
            edges: BTreeSet::new(),
        };
        let mut initial = State::default();
        for (&fact, &name) in &self.parameters {
            initial.0.insert(name, Interval::unknown(fact));
        }
        entries[0] = Some(initial);
        let mut pending = VecDeque::from([0]);
        while let Some(id) = pending.pop_front() {
            let block = &graph.blocks[id];
            let names = &self.blocks[id].uses;
            let mut state = entries[id].clone().unwrap();
            for (pos, &op) in block.operations.iter().enumerate() {
                if let Some(dest) = op.access().1 {
                    let result = state
                        .result(&names[pos], op, dest)
                        .expect("unchecked write");
                    state.0.insert(Name::Write(id, pos), result);
                }
            }
            let uses = &names[block.operations.len()];
            for (to, write) in block.end.edges() {
                let mut outgoing = state.clone();
                if let End::Branch(cmp, args, yes, _) = block.end
                    && outgoing.assume(uses, args, cmp, to == yes).is_none()
                {
                    continue;
                }
                if Some(to) == graph.replay {
                    outgoing.0.clear();
                } else if let Some(dest) = write {
                    let result = match block.end {
                        End::Check { operation, .. } => {
                            let Some(result) = state.result(uses, operation, dest) else {
                                continue;
                            };
                            result
                        }
                        // A tag refinement makes the payload available.
                        _ => Interval::unknown(dest),
                    };
                    outgoing.0.insert(Name::Edge(id, to), result);
                }
                ranges.edges.insert((id, to));
                // Read all phi inputs before overwriting any loop-carried name.
                let phis: Vec<_> = self.blocks[to]
                    .phis
                    .iter()
                    .map(|(&fact, inputs)| (Name::Phi(to, fact), outgoing.0[&inputs[&id]]))
                    .collect();
                outgoing.0.extend(phis);

                // Every structured cycle crosses a back edge. On those
                // edges each growing endpoint jumps to its signed extreme.
                if let Some(entry) = &mut entries[to] {
                    if !entry.merge(&outgoing, self.back_edges.contains(&(id, to))) {
                        continue;
                    }
                } else {
                    entries[to] = Some(outgoing);
                }
                pending.push_back(to);
            }
            ranges.before_end[id] = Some(state);
        }
        ranges
    }
}

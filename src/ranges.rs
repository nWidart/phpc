// Forward interval analysis of the final, inlined integer IR. Arithmetic
// temporaries have unique destinations. A proof belongs to one destination
// in one emitted body, never to a source function or PHP variable name.
use crate::ir::{Comparison, IntegerBody, JsonPlan, Op, Step, Value};
use std::collections::BTreeMap;

const MIN: i128 = i64::MIN as i128;
const MAX: i128 = i64::MAX as i128;

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize)]
pub struct Bounds(i128, i128);

impl Bounds {
    const ANY: Self = Self(MIN, MAX);

    fn hull(self, other: Self) -> Self {
        Self(self.0.min(other.0), self.1.max(other.1))
    }

    fn intersect(self, other: Self) -> Self {
        Self(self.0.max(other.0), self.1.min(other.1))
    }

    // Endpoints are always signed 64-bit inputs. Even MIN * MIN fits i128.
    fn apply(self, op: Op, other: Self) -> Self {
        let Self(a, b) = self;
        let Self(c, d) = other;
        match op {
            Op::Add => Self(a + c, b + d),
            Op::Sub => Self(a - d, b - c),
            Op::Mul => Self::corners([a * c, a * d, b * c, b * d]),
            Op::IntDiv if c > 0 || d < 0 => Self::corners([a / c, a / d, b / c, b / d]),
            Op::IntDiv => Self::ANY,
            Op::And if a >= 0 && c >= 0 => Self(0, b.min(d)),
            Op::And if a >= 0 => Self(0, b),
            Op::And if c >= 0 => Self(0, d),
            Op::And => Self::ANY,
        }
    }

    fn corners(values: [i128; 4]) -> Self {
        Self(*values.iter().min().unwrap(), *values.iter().max().unwrap())
    }
}

#[derive(Clone)]
struct State {
    slots: Vec<Bounds>,
    live: bool,
}

impl State {
    fn get(&self, value: Value) -> Bounds {
        match value {
            Value::Slot(i) => self.slots[i],
            Value::Literal(n) => Bounds(n.into(), n.into()),
            Value::NonInt(_) => Bounds(0, 1),
        }
    }

    fn narrow(&mut self, value: Value, bound: Bounds) {
        let restricted = self.get(value).intersect(bound);
        if restricted.0 > restricted.1 {
            self.live = false;
        } else if let Value::Slot(i) = value {
            self.slots[i] = restricted;
        }
    }

    fn assume(&mut self, [x, y]: [Value; 2], cmp: Comparison, taken: bool) {
        use Comparison::*;
        let a = self.get(x);
        let b = self.get(y);
        match (cmp, taken) {
            (Less, true) | (GreaterEqual, false) => self.less(x, y, 1),
            (LessEqual, true) | (Greater, false) => self.less(x, y, 0),
            (Greater, true) | (LessEqual, false) => self.less(y, x, 1),
            (GreaterEqual, true) | (Less, false) => self.less(y, x, 0),
            (Equal, true) | (NotEqual, false) => {
                self.narrow(x, b);
                self.narrow(y, a);
            }
            (NotEqual, true) | (Equal, false) => {
                // A single interval can only exclude an endpoint.
                if a.0 == a.1 {
                    self.exclude(y, a.0);
                }
                if b.0 == b.1 {
                    self.exclude(x, b.0);
                }
            }
        }
    }

    fn less(&mut self, x: Value, y: Value, gap: i128) {
        self.narrow(x, Bounds(MIN, self.get(y).1 - gap));
        self.narrow(y, Bounds(self.get(x).0 + gap, MAX));
    }

    fn exclude(&mut self, value: Value, n: i128) {
        let Bounds(lo, hi) = self.get(value);
        self.narrow(
            value,
            Bounds(lo + i128::from(lo == n), hi - i128::from(hi == n)),
        );
    }

    fn merge(&mut self, other: &Self) {
        if !self.live {
            self.clone_from(other);
        } else if other.live {
            for (slot, &incoming) in self.slots.iter_mut().zip(&other.slots) {
                *slot = slot.hull(incoming);
            }
        }
    }

    // The grammar only permits a single, non-nested loop. Invalidate all
    // loop-carried writes before analyzing any iteration, even conditional
    // writes. The same conservative state covers zero trips and loop exit.
    fn forget_writes(&mut self, steps: &[Step]) {
        for step in steps {
            match step {
                Step::Set { dest, .. }
                | Step::Exit { dest, .. }
                | Step::Binary { dest, .. }
                | Step::Property { dest, .. }
                | Step::Field { dest, .. }
                | Step::Join { dest } => self.slots[*dest] = Bounds::ANY,
                Step::Branch { yes, no, .. } => {
                    self.forget_writes(yes);
                    self.forget_writes(no);
                }
                Step::Each { .. } | Step::Loop { .. } => self.slots.fill(Bounds::ANY),
            }
        }
    }
}

pub type Proofs = BTreeMap<usize, Bounds>;

struct Analysis<'a> {
    json: Option<&'a JsonPlan>,
    proofs: Proofs,
    exits: BTreeMap<usize, State>,
}

pub fn prove(body: &IntegerBody, json: Option<&JsonPlan>) -> Proofs {
    let mut state = State {
        slots: vec![Bounds::ANY; body.slots],
        live: true,
    };
    if let Some(plan) = json {
        // Only the fused entry passed the schema guards in phpc_json_read.
        state.slots[1] = Bounds(plan.option.min.into(), plan.option.max.into());
    }
    let mut analysis = Analysis {
        json,
        proofs: Proofs::new(),
        exits: BTreeMap::new(),
    };
    analysis.visit(&mut state, &body.steps);
    analysis.proofs
}

impl Analysis<'_> {
    fn iterations(
        &mut self,
        state: &mut State,
        body: &[Step],
        counter: Option<(usize, Bounds)>,
        count: i128,
    ) {
        if count == 0 {
            return;
        }
        let mut iteration = state.clone();
        iteration.forget_writes(body);
        if let Some((index, bounds)) = counter {
            iteration.narrow(Value::Slot(index), bounds);
        }

        // Recognize a single trailing sum += delta (or -=). First bound
        // delta for ANY carried state. Discard these speculative facts and
        // exits. Then analyze the real body with a bound on all possible
        // inputs to the update, including the first and last iteration.
        let reduction = self.reduction(&iteration, body);
        if let Some((slot, delta)) = reduction {
            iteration.slots[slot] = accumulated(state.slots[slot], delta, count - 1);
        }
        self.visit(&mut iteration, body);

        let after =
            reduction.map(|(slot, delta)| (slot, accumulated(state.slots[slot], delta, count)));
        state.forget_writes(body);
        if let Some((slot, bounds)) = after {
            state.slots[slot] = bounds;
        }
    }

    fn reduction(&self, inputs: &State, body: &[Step]) -> Option<(usize, Bounds)> {
        let [
            prefix @ ..,
            Step::Binary {
                dest: temp,
                op,
                args: [Value::Slot(left), right],
            },
            Step::Set {
                dest,
                value: Value::Slot(src),
            },
        ] = body
        else {
            return None;
        };
        if left != dest || temp != src || !matches!(op, Op::Add | Op::Sub) || assigns(prefix, *dest)
        {
            return None;
        }
        let mut probe = Analysis {
            json: self.json,
            proofs: Proofs::new(),
            exits: BTreeMap::new(),
        };
        let mut before = inputs.clone();
        probe.visit(&mut before, prefix);
        if !before.live {
            return None;
        }
        let Bounds(lo, hi) = before.get(*right);
        let delta = if matches!(op, Op::Add) {
            Bounds(lo, hi)
        } else {
            Bounds(-hi, -lo)
        };
        Some((*dest, delta))
    }

    fn visit(&mut self, state: &mut State, steps: &[Step]) {
        for step in steps {
            if let Step::Join { dest } = step {
                if let Some(returned) = self.exits.remove(dest) {
                    state.merge(&returned);
                }
                continue;
            }
            if !state.live {
                continue;
            }
            match *step {
                Step::Join { .. } => unreachable!(),
                Step::Exit { dest, value } => {
                    state.slots[dest] = state.get(value);
                    self.exits
                        .entry(dest)
                        .and_modify(|saved| saved.merge(state))
                        .or_insert_with(|| state.clone());
                    state.live = false;
                }
                Step::Set { dest, value } => state.slots[dest] = state.get(value),
                Step::Binary {
                    dest,
                    op,
                    args: [x, y],
                } => {
                    let result = state.get(x).apply(op, state.get(y));
                    let success = result.intersect(Bounds::ANY);
                    if matches!(op, Op::Add | Op::Sub | Op::Mul) && result == success {
                        self.proofs.insert(dest, result);
                    }
                    // Overflow exits to PHP before any subsequent instruction.
                    state.live = success.0 <= success.1;
                    state.slots[dest] = success;
                }
                Step::Branch {
                    comparison,
                    args,
                    ref yes,
                    ref no,
                } => {
                    let mut other = state.clone();
                    state.assume(args, comparison, true);
                    other.assume(args, comparison, false);
                    self.visit(state, yes);
                    self.visit(&mut other, no);
                    state.merge(&other);
                }
                Step::Loop {
                    index,
                    start,
                    limit,
                    inclusive,
                    ref body,
                } => {
                    let start = i128::from(start);
                    let max = state.slots[limit].1;
                    // Inclusive MAX replays before the first iteration.
                    let last = (max - i128::from(!inclusive)).min(MAX - 1);
                    self.iterations(
                        state,
                        body,
                        Some((index, Bounds(start, last))),
                        (last + 1 - start).max(0),
                    );
                    state.slots[index] = Bounds(start, start.max(last + 1));
                }
                Step::Each { ref body, .. } => {
                    // A Zend HashTable stores its element count as uint32_t.
                    let count = self
                        .json
                        .map_or(i128::from(u32::MAX), |p| p.max_rows as i128);
                    self.iterations(state, body, None, count);
                }
                Step::Property { dest, .. } => state.slots[dest] = Bounds::ANY,
                Step::Field { dest, ref key } => {
                    state.slots[dest] = self
                        .json
                        .and_then(|schema| schema.fields.iter().find(|f| f.name == *key))
                        .map_or(Bounds::ANY, |f| Bounds(f.min.into(), f.max.into()));
                }
            }
        }
    }
}

// Only Set writes an existing PHP local. Arithmetic, field and return
// destinations are fresh temporaries. Reject nested loops defensively.
fn assigns(steps: &[Step], slot: usize) -> bool {
    steps.iter().any(|step| match step {
        Step::Set { dest, .. } => *dest == slot,
        Step::Branch { yes, no, .. } => assigns(yes, slot) || assigns(no, slot),
        Step::Loop { .. } | Step::Each { .. } => true,
        _ => false,
    })
}

// Include zero updates. Both the trip bound and each delta have magnitude
// at most 2^63, so even the widest reduction fits the i128 analysis domain.
fn accumulated(initial: Bounds, delta: Bounds, count: i128) -> Bounds {
    Bounds(
        initial.0 + delta.0.min(0) * count,
        initial.1 + delta.1.max(0) * count,
    )
    .intersect(Bounds::ANY)
}

#[cfg(test)]
mod tests {
    use super::*;

    const VALUES: [i128; 11] = [MIN, MIN + 1, -257, -2, -1, 0, 1, 2, 255, MAX - 1, MAX];

    fn intervals() -> impl Iterator<Item = (Bounds, &'static [i128])> {
        (0..VALUES.len()).flat_map(|i| {
            (i..VALUES.len()).map(move |j| (Bounds(VALUES[i], VALUES[j]), &VALUES[i..=j]))
        })
    }

    fn contains(Bounds(lo, hi): Bounds, value: i128) -> bool {
        (lo..=hi).contains(&value)
    }

    #[test]
    fn arithmetic_encloses_all_successful_sample_pairs() {
        for (lhs, xs) in intervals() {
            for (rhs, ys) in intervals() {
                for &x in xs {
                    for &y in ys {
                        for (op, value) in [
                            (Op::Add, x + y),
                            (Op::Sub, x - y),
                            (Op::Mul, x * y),
                            (Op::And, x & y),
                        ] {
                            assert!(contains(lhs.apply(op, rhs), value));
                        }
                        if y != 0 && contains(Bounds::ANY, x / y) {
                            assert!(contains(lhs.apply(Op::IntDiv, rhs), x / y));
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn both_comparison_edges_preserve_every_reachable_pair() {
        use Comparison::*;
        for (lhs, xs) in intervals() {
            for (rhs, ys) in intervals() {
                for cmp in [Less, LessEqual, Greater, GreaterEqual, Equal, NotEqual] {
                    let edges = [false, true].map(|taken| {
                        let mut state = State {
                            slots: vec![lhs, rhs],
                            live: true,
                        };
                        state.assume([Value::Slot(0), Value::Slot(1)], cmp, taken);
                        state
                    });
                    for &x in xs {
                        for &y in ys {
                            let taken = match cmp {
                                Less => x < y,
                                LessEqual => x <= y,
                                Greater => x > y,
                                GreaterEqual => x >= y,
                                Equal => x == y,
                                NotEqual => x != y,
                            };
                            let edge = &edges[usize::from(taken)];
                            assert!(
                                edge.live
                                    && contains(edge.slots[0], x)
                                    && contains(edge.slots[1], y)
                            );
                        }
                    }
                }
            }
        }
    }
}

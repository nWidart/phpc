use super::super::{
    Comparison, Instruction, Op, RegionResult, Step, Value,
    tests::{Machine, parse, stock},
};
use super::ranges::{Interval, Ranges};
use super::*;
use serde_json::{Value as Json, json};

// Execute the scalar fixtures using only SSA names. Preserve the raw input
// behind a tag until a successful refinement makes its payload available.
fn run(ssa: &Ssa, graph: &Graph<'_>, body: &IntegerBody, args: &Json, ranges: &Ranges) -> Json {
    let mut values = BTreeMap::new();
    for (i, arg) in args.as_array().unwrap().iter().enumerate() {
        values.insert(Name::Parameter(Fact::parameter(body, i)), arg.as_i64());
    }
    let mut id = 0;
    let mut previous = 0;
    for _ in 0..1000 {
        let block = &graph.blocks[id];
        let names = &ssa.blocks[id];
        let bounds = ranges.at(id).expect("executed block marked unreachable");
        // Phi assignments are simultaneous, including on a back edge.
        let merged: Vec<_> = names
            .phis
            .iter()
            .map(|(&fact, inputs)| (Name::Phi(id, fact), values[&inputs[&previous]]))
            .collect();
        values.extend(merged);

        let read = |values: &BTreeMap<Name, Option<i64>>, pos: usize, value: Value| {
            let raw = |fact| values[&names.uses[pos][&fact]];
            match value {
                Value::Literal(n) => n,
                Value::NonInt(i) => i64::from(raw(Fact::Tag(i)).is_none()),
                Value::Slot(i) => raw(Fact::Slot(i)).unwrap(),
            }
        };
        for (pos, operation) in block.operations.iter().enumerate() {
            let value = match *operation {
                Instruction::Step(Step::Set { value, .. } | Step::Exit { value, .. }) => {
                    read(&values, pos, *value)
                }
                Instruction::Step(Step::Join { .. }) => continue,
                Instruction::Step(Step::Binary {
                    op: Op::And, args, ..
                }) => {
                    let [a, b] = args.map(|arg| read(&values, pos, arg));
                    a & b
                }
                Instruction::Initialize(_, start) => start,
                Instruction::Increment(i) => read(&values, pos, Value::Slot(i)) + 1,
                _ => panic!("operation outside scalar fixtures"),
            };
            values.insert(Name::Write(id, pos), Some(value));
            assert!(bounds.contains_key(&Name::Write(id, pos)));
        }
        // Check every visit, including intermediate and loop-carried values.
        // The concrete machine stores the raw parameter behind a tag.
        for (&name, &Interval(lo, hi)) in bounds {
            let actual = match name {
                Name::Parameter(Fact::Tag(_)) => i128::from(values[&name].is_none()),
                _ => i128::from(values[&name].unwrap()),
            };
            assert!(
                (lo..=hi).contains(&actual),
                "{args} block {id} {name:?}: {actual} outside [{lo}, {hi}]"
            );
        }
        for name in names.uses.iter().flat_map(|uses| uses.values()) {
            assert!(bounds.contains_key(name));
        }
        for &fact in names.phis.keys() {
            assert!(bounds.contains_key(&Name::Phi(id, fact)));
        }
        let pos = block.operations.len();
        let value = |arg| read(&values, pos, arg);
        previous = id;
        id = match block.end {
            End::Jump(next) => next,
            End::Branch(cmp, args, yes, no) => {
                let [a, b] = args.map(value);
                let taken = match cmp {
                    Comparison::Equal => a == b,
                    Comparison::NotEqual => a != b,
                    Comparison::Less => a < b,
                    Comparison::LessEqual => a <= b,
                    Comparison::Greater => a > b,
                    Comparison::GreaterEqual => a >= b,
                };
                let next = if taken { yes } else { no };
                if let Value::NonInt(i) = args[0]
                    && a == 0
                {
                    let tag = names.uses[pos][&Fact::Tag(i)];
                    values.insert(Name::Edge(id, next), values[&tag]);
                }
                next
            }
            End::Check {
                operation: Instruction::Interrupt,
                success,
                ..
            } => success,
            End::Check {
                operation: Instruction::Step(Step::Binary { op, args, .. }),
                success,
                failure,
            } => {
                let [a, b] = args.map(value);
                let result = match op {
                    Op::Add => a.checked_add(b),
                    Op::Sub => a.checked_sub(b),
                    Op::Mul => a.checked_mul(b),
                    Op::Rem => (b != 0).then(|| a.wrapping_rem(b)),
                    Op::IntDiv => a.checked_div(b),
                    Op::And => unreachable!(),
                };
                if result.is_some() {
                    values.insert(Name::Edge(id, success), result);
                    success
                } else {
                    failure
                }
            }
            End::Return(RegionResult::Integer(arg)) => return json!(value(arg)),
            End::Replay => return json!("replay"),
            _ => panic!("terminator outside scalar fixtures"),
        };
        assert!(
            ranges.edges.contains(&(previous, id)),
            "{args} edge {previous} to {id}"
        );
        let edge = Name::Edge(previous, id);
        if values.contains_key(&edge) {
            assert!(ranges.at(id).unwrap().contains_key(&edge));
        }
    }
    panic!("SSA fixture did not terminate")
}

pub(super) fn compare(source: &str, cases: Json) -> Ssa {
    let (body, n) = parse(source);
    let graph = Graph::lower(&body, n).unwrap();
    let ssa = Ssa::build(&graph, &body, n).unwrap();
    let ranges = ssa.ranges(&graph);
    let expected = stock(source, &cases);
    for (i, args) in cases.as_array().unwrap().iter().enumerate() {
        let actual = run(&ssa, &graph, &body, args, &ranges);
        assert_eq!(actual, Machine::run(&graph, body.slots, args), "{args}");
        assert_eq!(actual, expected[i], "{args}");
    }
    ssa
}

const LOOP: &str = r#"
    function sample(int $n, int $seed): int {
        $a = $seed;
        $b = 5;
        for ($i = 0; $i < $n; ++$i) {
            $a += $i;
            $b += $a;
        }
        return $b - $a;
    }"#;

#[test]
fn two_accumulators_have_distinct_initial_and_carried_values() {
    let ssa = compare(
        LOOP,
        json!([[-1, 3], [0, 7], [1, 4], [6, -2], [3, i64::MAX]]),
    );
    let header = ssa
        .blocks
        .iter()
        .find(|block| !block.phis.is_empty())
        .unwrap();
    assert_eq!(header.phis.len(), 3); // counter and both accumulators
    for inputs in header.phis.values() {
        assert_eq!(inputs.len(), 2);
        assert_ne!(
            inputs.first_key_value().unwrap().1,
            inputs.last_key_value().unwrap().1
        );
    }
}

const BRANCH: &str = r#"
    function sample(int $x): int {
        if ($x < 0) { $y = 7; $unused = 8; }
        else { $y = $x + 2; $unused = 5; }
        return $y;
    }"#;

#[test]
fn only_live_branch_assignments_merge() {
    let ssa = compare(BRANCH, json!([[-1], [0], [9], [i64::MAX]]));
    assert_eq!(ssa.blocks.iter().map(|b| b.phis.len()).sum::<usize>(), 1);
}

#[test]
fn each_arm_must_supply_its_own_input() {
    let (body, n) = parse(BRANCH);
    let graph = Graph::lower(&body, n).unwrap();
    let flow = Flow::new(&graph, &body, n).unwrap();
    let mut ssa = Ssa::build(&graph, &body, n).unwrap();
    let join = ssa
        .blocks
        .iter()
        .position(|block| !block.phis.is_empty())
        .unwrap();
    assert_eq!(flow.dominators[join], BTreeSet::from([0, join]));
    assert_eq!(ssa.blocks[join].phis.len(), 1);
    let fact = *ssa.blocks[join].phis.keys().next().unwrap();
    let inputs = ssa.blocks[join].phis.get_mut(&fact).unwrap();
    let (pred, name) = inputs.pop_first().unwrap();
    let wrong = *inputs.values().next().unwrap();
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidInputs(join)));
    let inputs = ssa.blocks[join].phis.get_mut(&fact).unwrap();
    inputs.insert(0, name);
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidInputs(join)));
    let inputs = ssa.blocks[join].phis.get_mut(&fact).unwrap();
    inputs.remove(&0);
    inputs.insert(pred, wrong);
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidUse(pred)));
}

#[test]
fn early_returns_and_unknown_input_keep_the_tag_separate() {
    let source = r#"
        function sample(mixed $x): int {
            if (!is_int($x)) { return 12; }
            if ($x < 0) { return 3; }
            return $x + 1;
        }"#;
    compare(
        source,
        json!([[null], ["7"], [false], [-4], [0], [i64::MAX]]),
    );
    let (body, n) = parse(source);
    let graph = Graph::lower(&body, n).unwrap();
    let flow = Flow::new(&graph, &body, n).unwrap();
    let mut ssa = Ssa::build(&graph, &body, n).unwrap();
    let End::Branch(_, _, _, int) = graph.blocks[0].end else {
        panic!()
    };
    let tag = ssa.blocks[0].uses[0][&Fact::Tag(0)];
    assert_eq!(tag, Name::Parameter(Fact::Tag(0)));
    let uses = &mut ssa.blocks[int].uses[0];
    assert_eq!(uses.insert(Fact::Slot(0), tag), Some(Name::Edge(0, int)));
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidUse(int)));
}

#[test]
fn stale_loop_entry_and_missing_back_edge_are_rejected() {
    let (body, n) = parse(LOOP);
    let graph = Graph::lower(&body, n).unwrap();
    let flow = Flow::new(&graph, &body, n).unwrap();
    let mut ssa = Ssa::build(&graph, &body, n).unwrap();
    let End::Jump(header) = graph.blocks[0].end else {
        panic!()
    };
    let End::Branch(_, [Value::Slot(index), _], ..) = graph.blocks[header].end else {
        panic!()
    };
    let counter = Fact::Slot(index);
    let initial = ssa.blocks[header].phis[&counter][&0];
    let carried = ssa.blocks[header].uses[0].insert(counter, initial).unwrap();
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidUse(header)));
    ssa.blocks[header].uses[0].insert(counter, carried);
    ssa.blocks[header]
        .phis
        .get_mut(&counter)
        .unwrap()
        .retain(|&pred, _| pred == 0);
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidInputs(header)));
}

#[test]
fn replay_discards_checked_results_and_return_uses_only_success() {
    let (body, n) = parse("function sample(int $x): int { return $x + 1; }");
    let mut graph = Graph::lower(&body, n).unwrap();
    let flow = Flow::new(&graph, &body, n).unwrap();
    let mut ssa = Ssa::build(&graph, &body, n).unwrap();
    let End::Check {
        success, failure, ..
    } = graph.blocks[0].end
    else {
        panic!()
    };
    let result = Name::Edge(0, success);
    assert_eq!(ssa.blocks[success].uses[0].values().next(), Some(&result));
    ssa.blocks[failure].uses[0].insert(Fact::Slot(1), result);
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidUse(failure)));
    ssa.blocks[failure].uses[0].clear();
    ssa.blocks[success].uses[0].clear();
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidUse(success)));
    graph.blocks[success].end = End::Return(RegionResult::Integer(Value::Slot(0)));
    assert_eq!(
        Ssa::build(&graph, &body, n).err(),
        Some(Error::InvalidUse(success))
    );
    graph.blocks[success].end = End::Return(body.result);
    graph.blocks[failure].end = End::Return(RegionResult::Integer(Value::Literal(0)));
    assert_eq!(
        Ssa::build(&graph, &body, n).err(),
        Some(Error::InvalidEdge(0, failure))
    );
}

#[test]
fn an_unused_overflow_still_replays() {
    let (body, n) = parse("function sample(int $x): int { $unused = $x - 1; return 7; }");
    let graph = Graph::lower(&body, n).unwrap();
    let ssa = Ssa::build(&graph, &body, n).unwrap();
    let ranges = ssa.ranges(&graph);
    for (x, expected) in [(0, json!(7)), (i64::MIN, json!("replay"))] {
        let args = json!([x]);
        assert_eq!(run(&ssa, &graph, &body, &args, &ranges), expected);
        assert_eq!(Machine::run(&graph, body.slots, &args), expected);
    }
}

#[test]
fn conditional_updates_flow_through_the_back_edge_and_early_return() {
    compare(
        r#"
        function sample(int $n): int {
            $sum = 5;
            for ($i = 0; $i < $n; ++$i) {
                if ($i === 4) { return $sum; }
                if ($i > 0) { $sum += $i; }
            }
            return $sum + 1;
        }"#,
        json!([[0], [1], [3], [4], [5], [12]]),
    );
}

#[test]
fn a_read_cannot_use_its_own_or_a_later_write() {
    let (body, n) = parse("function sample(int $x): int { $a = $x; $a = $a; $a = 9; return $a; }");
    let graph = Graph::lower(&body, n).unwrap();
    let flow = Flow::new(&graph, &body, n).unwrap();
    let mut ssa = Ssa::build(&graph, &body, n).unwrap();
    let read = &ssa.blocks[0].uses[1];
    let fact = *read.keys().next().unwrap();
    assert_eq!(read[&fact], Name::Write(0, 0));
    for pos in [1, 2] {
        ssa.blocks[0].uses[1].insert(fact, Name::Write(0, pos));
        assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidUse(0)));
    }
}

#[test]
fn row_guards_and_continue_edges_do_not_carry_payloads_into_the_next_row() {
    let (body, n) = parse(
        r#"
        function sample(array $rows): array {
            $out = [];
            foreach ($rows as $item) {
                if (!is_int($item)) { continue; }
                if ($item < 0) { continue; }
                $out[] = $item + 1;
            }
            return $out;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    let flow = Flow::new(&graph, &body, n).unwrap();
    let ssa = Ssa::build(&graph, &body, n).unwrap();
    let header = graph
        .blocks
        .iter()
        .position(|b| matches!(b.end, End::Next { .. }))
        .unwrap();
    assert_eq!(flow.predecessors[header].len(), 4);
    assert!(ssa.blocks.iter().all(|block| block.phis.is_empty()));
    let ranges = ssa.ranges(&graph);
    assert_eq!(ssa.back_edges.len(), 3);
    assert!(ssa.back_edges.is_subset(&ranges.edges));
    // Each new row starts without the previous tag or its integer payload.
    assert_eq!(ranges.at(header).unwrap().len(), 1);
    assert!(
        ranges
            .at(header)
            .unwrap()
            .contains_key(&Name::Parameter(Fact::Slot(0)))
    );
}

#[test]
fn shared_replay_needs_no_live_inputs_even_when_a_parameter_dominates() {
    let (body, n) = parse("function sample(int $x): int { return ($x + 1) * 2; }");
    let graph = Graph::lower(&body, n).unwrap();
    let flow = Flow::new(&graph, &body, n).unwrap();
    let mut ssa = Ssa::build(&graph, &body, n).unwrap();
    let replay = graph.replay.unwrap();
    assert_eq!(flow.predecessors[replay].len(), 2);
    let fact = Fact::Slot(0);
    let inputs = flow.predecessors[replay]
        .iter()
        .map(|&pred| (pred, Name::Parameter(fact)))
        .collect();
    ssa.blocks[replay].phis.insert(fact, inputs);
    assert_eq!(ssa.verify(&graph, &flow), Err(Error::InvalidInputs(replay)));
}

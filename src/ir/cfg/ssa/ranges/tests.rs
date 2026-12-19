use super::super::tests::compare;
use super::*;
use crate::ir::cfg::tests::parse;
use serde_json::{Value as Json, json};

#[test]
fn branches_restrict_both_operands_and_ignore_impossible_phi_inputs() {
    let (body, n) = parse(
        r#"
        function sample(int $x, int $y): int {
            if ($x < $y) {
                if ($x >= 0) { $a = 3; } else { $a = 7; }
            } else {
                if ($y > $y) { $a = 99; } else { $a = 5; }
            }
            return $a;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    let ssa = Ssa::build(&graph, &body, n).unwrap();
    let ranges = ssa.ranges(&graph);
    let End::Branch(_, _, yes, no) = graph.blocks[0].end else {
        panic!()
    };
    let x = Name::Parameter(Fact::Slot(0));
    let y = Name::Parameter(Fact::Slot(1));
    assert_eq!(ranges.at(yes).unwrap()[&x], Interval(MIN, MAX - 1));
    assert_eq!(ranges.at(yes).unwrap()[&y], Interval(MIN + 1, MAX));
    assert_eq!(ranges.at(no).unwrap()[&x], Interval::ANY);
    let End::Branch(_, _, impossible, _) = graph.blocks[no].end else {
        panic!()
    };
    assert!(!ranges.edges.contains(&(no, impossible)));
    assert!(ranges.at(impossible).is_none());
    let exit = graph
        .blocks
        .iter()
        .position(|b| matches!(b.end, End::Return(_)))
        .unwrap();
    let result = *ssa.blocks[exit]
        .uses
        .last()
        .unwrap()
        .values()
        .next()
        .unwrap();
    assert!(matches!(result, Name::Phi(..)));
    assert_eq!(ranges.at(exit).unwrap()[&result], Interval(3, 7));
    assert_eq!(ranges.at(exit).unwrap()[&x], Interval::ANY);
}

#[test]
fn overflow_only_arm_cannot_reach_the_return_join() {
    let (body, n) = parse(
        r#"
        function sample(int $x): int {
            if ($x === 9223372036854775807) { return $x + 1; }
            return $x + 1;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    let ssa = Ssa::build(&graph, &body, n).unwrap();
    let ranges = ssa.ranges(&graph);
    let End::Branch(_, _, yes, no) = graph.blocks[0].end else {
        panic!()
    };
    let replay = graph.replay.unwrap();
    assert!(ranges.at(replay).unwrap().is_empty());
    for id in [yes, no] {
        let End::Check {
            success, failure, ..
        } = graph.blocks[id].end
        else {
            panic!()
        };
        assert_eq!(failure, replay);
        assert!(ranges.edges.contains(&(id, replay)));
        let name = Name::Edge(id, success);
        assert!(!ranges.at(id).unwrap().contains_key(&name));
        if id == yes {
            assert!(ranges.at(success).is_none());
            assert!(!ranges.edges.contains(&(id, success)));
        } else {
            assert_eq!(
                ranges.at(id).unwrap()[&Name::Parameter(Fact::Slot(0))],
                Interval(MIN, MAX - 1)
            );
            assert_eq!(ranges.at(success).unwrap()[&name], Interval(MIN + 1, MAX));
        }
    }
}

#[test]
fn loop_widens_carried_values_but_narrows_the_body_and_keeps_interrupts() {
    let (body, n) = parse(
        r#"
        function sample(int $n): int {
            $sum = 5;
            for ($i = 1; $i <= $n; ++$i) { $sum -= 1; }
            return $sum + $i;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    let ssa = Ssa::build(&graph, &body, n).unwrap();
    let ranges = ssa.ranges(&graph);
    let End::Branch(_, _, replay, init) = graph.blocks[0].end else {
        panic!()
    };
    assert!(ranges.edges.contains(&(0, replay)));
    let End::Jump(header) = graph.blocks[init].end else {
        panic!()
    };
    let End::Branch(_, [Value::Slot(i), _], poll, done) = graph.blocks[header].end else {
        panic!()
    };
    let counter = Name::Phi(header, Fact::Slot(i));
    let sum = Name::Phi(header, Fact::Slot(1));
    let limit = Name::Parameter(Fact::Slot(0));
    let entry = ranges.at(header).unwrap();
    assert_eq!(entry[&counter], Interval(1, MAX));
    assert_eq!(entry[&sum], Interval(MIN, 5));
    assert_eq!(entry[&limit], Interval(MIN, MAX - 1));
    assert_eq!(ranges.at(done).unwrap()[&sum], Interval(MIN, 5));
    assert_eq!(ranges.at(poll).unwrap()[&counter], Interval(1, MAX - 1));
    assert_eq!(ranges.at(poll).unwrap()[&limit], Interval(1, MAX - 1));
    assert!(matches!(
        graph.blocks[poll].end,
        End::Check {
            operation: Instruction::Interrupt,
            ..
        }
    ));
    assert!(ranges.edges.contains(&(poll, replay)));
    assert!(ranges.at(replay).unwrap().is_empty());
}

#[test]
fn zero_trip_skips_the_poll_and_the_carried_input() {
    let (body, n) = parse(
        r#"
        function sample(int $n): int {
            if ($n > 0) { return 9; }
            $sum = 5;
            for ($i = 0; $i < $n; ++$i) { $sum += 1; }
            return $sum;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    let ssa = Ssa::build(&graph, &body, n).unwrap();
    let ranges = ssa.ranges(&graph);
    let &(back, header) = ssa.back_edges.first().unwrap();
    let End::Branch(_, _, poll, done) = graph.blocks[header].end else {
        panic!()
    };
    assert!(ranges.at(poll).is_none());
    assert!(ranges.at(back).is_none());
    assert_eq!(
        ranges.at(done).unwrap()[&Name::Phi(header, Fact::Slot(2))],
        Interval::point(5)
    );
}

#[test]
fn unknown_payload_is_independent_of_its_tag() {
    let (body, n) = parse(
        r#"
        function sample(mixed $x): int {
            if (!is_int($x)) { return 12; }
            return $x & 127;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    let ranges = Ssa::build(&graph, &body, n).unwrap().ranges(&graph);
    let End::Branch(_, _, other, int) = graph.blocks[0].end else {
        panic!()
    };
    let tag = Name::Parameter(Fact::Tag(0));
    let payload = Name::Edge(0, int);
    assert_eq!(ranges.at(other).unwrap()[&tag], Interval::point(1));
    assert!(!ranges.at(other).unwrap().contains_key(&payload));
    assert_eq!(ranges.at(int).unwrap()[&tag], Interval::point(0));
    assert_eq!(ranges.at(int).unwrap()[&payload], Interval::ANY);
    assert_eq!(
        ranges.at(int).unwrap()[&Name::Write(int, 0)],
        Interval(0, 127)
    );
}

#[test]
fn checked_byte_is_bounded_only_after_the_read() {
    let (body, n) = parse("function sample(string $s, int $i): int { return ord($s[$i]); }");
    let graph = Graph::lower(&body, n).unwrap();
    let ranges = Ssa::build(&graph, &body, n).unwrap().ranges(&graph);
    let End::Check {
        success, failure, ..
    } = graph.blocks[0].end
    else {
        panic!()
    };
    assert_eq!(
        ranges.at(success).unwrap()[&Name::Edge(0, success)],
        Interval(0, 255)
    );
    assert!(ranges.at(failure).unwrap().is_empty());
}

const VALUES: [i64; 9] = [
    i64::MIN,
    i64::MIN + 1,
    -3,
    -1,
    0,
    1,
    3,
    i64::MAX - 1,
    i64::MAX,
];

#[test]
fn generated_arithmetic_encloses_successes_and_rejects_impossible_singletons() {
    let intervals = || {
        VALUES.iter().enumerate().flat_map(|(i, &lo)| {
            (i..VALUES.len()).map(move |j| (Interval(lo.into(), VALUES[j].into()), &VALUES[i..=j]))
        })
    };
    for (a, xs) in intervals() {
        for (b, ys) in intervals() {
            for &x in xs {
                for &y in ys {
                    for (op, concrete) in [
                        (Op::Add, x.checked_add(y)),
                        (Op::Sub, x.checked_sub(y)),
                        (Op::Mul, x.checked_mul(y)),
                        (Op::IntDiv, x.checked_div(y)),
                        (Op::Rem, (y != 0).then(|| x.wrapping_rem(y))),
                        (Op::And, Some(x & y)),
                    ] {
                        let inferred = a.binary(op, b);
                        if let Some(value) = concrete {
                            let Interval(lo, hi) = inferred.unwrap();
                            assert!(MIN <= lo && hi <= MAX);
                            assert!((lo..=hi).contains(&i128::from(value)));
                        }
                        if xs.len() == 1 && ys.len() == 1 {
                            assert_eq!(inferred, concrete.map(Interval::point));
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn generated_paths_agree_with_concrete_ssa_slots_and_php() {
    // All six comparisons, both arms of the join, zero and multiple trips,
    // a carried update, an early return, and overflow at different iterations.
    let mut cases = vec![];
    for limit in -1..=6 {
        for value in VALUES
            .map(|x| json!(x))
            .into_iter()
            .chain([Json::Null, json!("3")])
        {
            cases.push(json!([limit, value]));
        }
    }
    for cmp in ["<", "<=", ">", ">=", "===", "!=="] {
        compare(
            &format!(
                r#"
            function sample(int $n, mixed $x): int {{
                if (!is_int($x)) {{ return 12; }}
                if ($x {cmp} 0) {{ $sum = $x; }} else {{ $sum = $x & 7; }}
                for ($i = 0; $i < $n; ++$i) {{
                    if ($i === 4) {{ return $sum; }}
                    $sum += $i;
                }}
                return $sum;
            }}"#
            ),
            json!(cases),
        );
    }
}

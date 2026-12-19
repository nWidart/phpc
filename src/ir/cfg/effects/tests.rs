use super::*;
use crate::ir::cfg::tests::{Machine, parse, stock};
use serde_json::json;

const BUILD: &str = r#"
    function sample(array $rows): array {
        $out = [];
        foreach ($rows as $x) {
            if (!is_int($x)) { continue; }
            $out[] = intdiv(12, $x);
        }
        return $out;
    }"#;

#[test]
fn late_failure_discards_private_appends_before_php_reports_division_by_zero() {
    let (body, n) = parse(BUILD);
    let graph = Graph::lower(&body, n).unwrap();
    let safety = graph.replay_safety().unwrap();
    let replay = graph.replay.unwrap();
    let mut checks = vec![];
    for (id, block) in graph.blocks.iter().enumerate() {
        if let End::Check {
            operation, failure, ..
        } = block.end
        {
            assert_eq!(failure, replay);
            assert_eq!(safety.edges[&(id, failure)], None);
            checks.push(operation.effect());
        }
    }
    use Effect::*;
    assert_eq!(checks.len(), 4);
    for effect in [GuardedRead, InterruptPoll, CheckedArithmetic, CheckedAppend] {
        assert!(checks.contains(&effect));
    }

    let cases = json!([[[]], [[3, null, -2]], [[0]], [[3, -2, 0]]]);
    let expected = stock(BUILD, &cases);
    assert_eq!(expected, json!([[], [4, -6], "replay", "replay"]));
    for (i, args) in cases.as_array().unwrap().iter().enumerate() {
        match Machine::try_run(&graph, body.slots, args) {
            Ok(value) => assert_eq!(value, expected[i]),
            Err((from, discarded)) => {
                assert_eq!(expected[i], "replay");
                assert!(matches!(
                    graph.blocks[from].end,
                    End::Check {
                        operation: Instruction::Step(Step::Binary { op: Op::IntDiv, .. }),
                        ..
                    }
                ));
                assert_eq!(discarded, if i == 2 { vec![] } else { vec![4, -6] });
            }
        }
    }
}

#[test]
fn a_failing_write_may_have_already_published_part_of_the_result() {
    let (body, n) = parse(BUILD);
    let mut graph = Graph::lower(&body, n).unwrap();
    let (id, block) = graph
        .blocks
        .iter_mut()
        .enumerate()
        .find(|(_, b)| {
            matches!(
                b.end,
                End::Check {
                    operation: Instruction::Step(Step::Append(_)),
                    ..
                }
            )
        })
        .unwrap();
    let End::Check {
        operation,
        success,
        failure,
    } = &mut block.end
    else {
        unreachable!()
    };
    let (success, failure) = (*success, *failure);
    *operation = Instruction::Barrier(Barrier::VisibleWrite);
    let safety = graph.replay_safety().unwrap();
    for to in [success, failure] {
        assert_eq!(safety.edges[&(id, to)], Some(Barrier::VisibleWrite));
    }
    assert!(matches!(
        graph.verify(&body, n),
        Err(Error::UnsafeReplay(_, Barrier::VisibleWrite))
    ));
}

#[test]
fn callback_reentry_on_a_back_edge_blocks_the_next_poll_but_not_the_entry_guard() {
    let (body, n) = parse(
        r#"
        function sample(int $n): int {
            for ($i = 0; $i <= $n; ++$i) { $x = 5; }
            return $i;
        }"#,
    );
    let mut graph = Graph::lower(&body, n).unwrap();
    let End::Branch(_, _, replay, init) = graph.blocks[0].end else {
        panic!()
    };
    let End::Jump(header) = graph.blocks[init].end else {
        panic!()
    };
    let End::Branch(_, _, poll, _) = graph.blocks[header].end else {
        panic!()
    };
    let End::Check {
        operation: Instruction::Interrupt,
        success,
        ..
    } = graph.blocks[poll].end
    else {
        panic!()
    };
    graph.blocks[success]
        .operations
        .push(Instruction::Barrier(Barrier::DynamicCall));
    let safety = graph.replay_safety().unwrap();
    assert_eq!(safety.edges[&(0, replay)], None);
    assert_eq!(safety.edges[&(init, header)], None);
    assert_eq!(safety.edges[&(poll, replay)], Some(Barrier::DynamicCall));
    assert_eq!(
        graph.verify(&body, n),
        Err(Error::UnsafeReplay(poll, Barrier::DynamicCall))
    );

    // Moving the action before the inclusive MAX guard also invalidates
    // the branch to replay, even though it is not an End::Check.
    let callback = graph.blocks[success].operations.pop().unwrap();
    graph.blocks[0].operations.push(callback);
    assert_eq!(
        graph.verify(&body, n),
        Err(Error::UnsafeReplay(0, Barrier::DynamicCall))
    );
}

#[test]
fn one_observable_arm_blocks_replay_after_a_join() {
    let (body, n) = parse(
        r#"
        function sample(int $x): int {
            if ($x < 0) { $y = 7; } else { $y = 5; }
            return $x + $y;
        }"#,
    );
    for reason in [
        Barrier::VisibleWrite,
        Barrier::Hook,
        Barrier::Diagnostic,
        Barrier::Unknown,
    ] {
        let mut graph = Graph::lower(&body, n).unwrap();
        let End::Branch(_, _, left, right) = graph.blocks[0].end else {
            panic!()
        };
        let End::Jump(join) = graph.blocks[left].end else {
            panic!()
        };
        graph.blocks[right]
            .operations
            .push(Instruction::Barrier(reason));
        let safety = graph.replay_safety().unwrap();
        assert_eq!(safety.edges[&(left, join)], None);
        assert_eq!(safety.edges[&(right, join)], Some(reason));
        assert_eq!(
            graph.verify(&body, n),
            Err(Error::UnsafeReplay(join, reason))
        );
    }
}

#[test]
fn unsupported_effects_are_rejected_even_without_a_later_check() {
    let (body, n) = parse("function sample(int $x): int { return $x & 1; }");
    let mut graph = Graph::lower(&body, n).unwrap();
    graph.blocks[0]
        .operations
        .push(Instruction::Barrier(Barrier::Unknown));
    assert_eq!(
        graph.verify(&body, n),
        Err(Error::UnsupportedEffect(0, Barrier::Unknown))
    );
}

#[test]
fn a_potentially_diagnostic_read_requires_a_silent_guard() {
    let (body, n) = parse("function sample(string $s, int $i): int { return ord($s[$i]); }");
    let mut graph = Graph::lower(&body, n).unwrap();
    let End::Check { operation, .. } = graph.blocks[0].end else {
        panic!()
    };
    assert_eq!(operation.effect(), Effect::GuardedRead);
    graph.blocks[0].operations.push(operation);
    assert_eq!(graph.verify(&body, n), Err(Error::InvalidCheck(0)));
}

#[test]
fn guarded_bytes_defer_relative_offsets_and_warning_handler_reentry_to_php() {
    let source = "function sample(string $s, int $i): int { return ord($s[$i]); }";
    let (body, n) = parse(source);
    let graph = Graph::lower(&body, n).unwrap();
    let cases = json!([["az", 0], ["az", 1], ["az", -1], ["az", 2], ["", 0]]);
    // Wrap the same expression in PHP and record every warning. The
    // handler reenters the reader with a valid offset and writes a trace.
    let observed = stock(
        &format!(
            r#"
        {}
        function sample(string $s, int $i): array {{
            $trace = [];
            set_error_handler(function ($level) use (&$trace) {{
                $trace[] = [$level === E_WARNING, readByte("!", 0)];
                return true;
            }});
            try {{ $value = readByte($s, $i); }}
            finally {{ restore_error_handler(); }}
            return [$value, $trace];
        }}"#,
            source.replace("sample", "readByte")
        ),
        &cases,
    );
    assert_eq!(
        observed,
        json!([
            [97, []],
            [122, []],
            [122, []],
            [0, [[true, 33]]],
            [0, [[true, 33]]]
        ])
    );
    for (i, args) in cases.as_array().unwrap().iter().enumerate() {
        let result = Machine::try_run(&graph, body.slots, args);
        if i < 2 {
            assert_eq!(result, Ok(observed[i][0].clone()));
        } else {
            assert_eq!(result, Err((0, vec![])));
        }
    }
}

#[test]
fn keyed_stores_and_the_intermediate_array_stay_private_across_loops() {
    let (body, n) = parse(
        r#"
        function sample(array $rows): array {
            $tmp = [];
            foreach ($rows as $key => $x) { $tmp[$key] = $x; }
            $out = [];
            for ($i = 0; $i < 3; ++$i) { $out[$i] = $i; }
            foreach ($tmp as $x) { $out[] = $x + 1; }
            return $out;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    let mut writes = 0;
    for op in graph.blocks.iter().flat_map(|b| &b.operations) {
        if let Instruction::Step(
            Step::StoreKey(_) | Step::StoreIndex { .. } | Step::NextTable { .. },
        ) = op
        {
            assert_eq!(op.effect(), Effect::PrivateWrite);
            writes += 1;
        }
    }
    assert_eq!(writes, 3);
    assert!(
        graph
            .replay_safety()
            .unwrap()
            .edges
            .values()
            .all(Option::is_none)
    );
}

use super::*;
use crate::ir::Body;
use serde_json::{Value as Json, json};
use std::process::Command;

pub(super) fn parse(source: &str) -> (IntegerBody, usize) {
    let source = format!("<?php declare(strict_types=1); {source}");
    let kernels = crate::frontend::parse(source)
        .unwrap()
        .candidates(false)
        .kernels;
    let kernel = kernels
        .into_iter()
        .find(|k| k.name == "sample")
        .expect("expected sample to lower");
    let Body::Integer(body) = kernel.body else {
        panic!("expected IntegerBody")
    };
    (*body, kernel.params.len())
}

// Execute only the operations in the fixtures. A failing check must take
// the graph's failure edge, even if the computed result is never used.
#[derive(Default)]
pub(super) struct Machine {
    slots: Vec<Option<i64>>,
    row: Option<i64>,
    cursor: usize,
    output: Vec<i64>,
}

impl Machine {
    fn value(&self, value: Value) -> i64 {
        match value {
            Value::Literal(n) => n,
            Value::Slot(i) => self.slots[i].unwrap(),
            Value::NonInt(i) => i64::from(self.slots[i].is_none()),
        }
    }

    fn execute(&mut self, op: Instruction<'_>, inputs: &Json) -> Option<()> {
        match op {
            Instruction::Step(Step::Set { dest, value } | Step::Exit { dest, value }) => {
                self.slots[*dest] = Some(self.value(*value))
            }
            Instruction::Step(Step::Binary { dest, op, args }) => {
                let [a, b] = args.map(|arg| self.value(arg));
                self.slots[*dest] = Some(match op {
                    Op::Add => a.checked_add(b)?,
                    Op::Sub => a.checked_sub(b)?,
                    Op::Mul => a.checked_mul(b)?,
                    Op::Rem => (b != 0).then(|| a.wrapping_rem(b))?,
                    Op::IntDiv => a.checked_div(b)?,
                    Op::And => a & b,
                });
            }
            Instruction::Step(Step::ReadString {
                dest,
                source,
                offset,
            }) => {
                let bytes = inputs[*source].as_str().unwrap().as_bytes();
                self.slots[*dest] = Some(match offset {
                    None => bytes.len() as i64,
                    Some(index) => {
                        i64::from(*bytes.get(usize::try_from(self.value(*index)).ok()?)?)
                    }
                });
            }
            Instruction::Step(Step::Append(value)) => self.output.push(self.value(*value)),
            Instruction::Step(Step::Join { .. }) | Instruction::Interrupt => {}
            Instruction::Initialize(i, start) => self.slots[i] = Some(start),
            Instruction::Increment(i) => self.slots[i] = Some(self.slots[i].unwrap() + 1),
            Instruction::Row(RowKind::Tested { slot }) => self.slots[slot] = self.row,
            _ => panic!("operation outside fixture subset"),
        }
        Some(())
    }

    pub(super) fn run(graph: &Graph<'_>, slots: usize, args: &Json) -> Json {
        Self::try_run(graph, slots, args).unwrap_or_else(|_| json!("replay"))
    }

    // Expose the failing predecessor and discarded buffer to replay tests.
    pub(super) fn try_run(
        graph: &Graph<'_>,
        slots: usize,
        args: &Json,
    ) -> std::result::Result<Json, (Id, Vec<i64>)> {
        let mut machine = Self {
            slots: args.as_array().unwrap().iter().map(Json::as_i64).collect(),
            ..Self::default()
        };
        machine.slots.resize(slots, None);
        let mut id = 0;
        let mut previous = 0;
        for _ in 0..1000 {
            let block = &graph.blocks[id];
            for operation in &block.operations {
                machine
                    .execute(*operation, args)
                    .expect("unchecked operation failed");
            }
            let next = match block.end {
                End::Open => panic!("unterminated block"),
                End::Jump(next) => next,
                End::Check {
                    operation,
                    success,
                    failure,
                } => {
                    if machine.execute(operation, args).is_some() {
                        success
                    } else {
                        failure
                    }
                }
                End::Branch(cmp, args, yes, no) => {
                    let [a, b] = args.map(|arg| machine.value(arg));
                    let taken = match cmp {
                        Comparison::Equal => a == b,
                        Comparison::NotEqual => a != b,
                        Comparison::Less => a < b,
                        Comparison::LessEqual => a <= b,
                        Comparison::Greater => a > b,
                        Comparison::GreaterEqual => a >= b,
                    };
                    if taken { yes } else { no }
                }
                End::Next {
                    array,
                    keyed,
                    row,
                    done,
                } => {
                    assert!(!keyed);
                    if let Some(item) = args[array].get(machine.cursor) {
                        machine.row = item.as_i64();
                        machine.cursor += 1;
                        row
                    } else {
                        done
                    }
                }
                End::Return(RegionResult::Integer(value)) => {
                    return Ok(json!(machine.value(value)));
                }
                End::Return(RegionResult::Array) => return Ok(json!(machine.output)),
                End::Replay => return Err((previous, machine.output)),
            };
            previous = id;
            id = next;
        }
        panic!("graph did not terminate")
    }
}

// In these fixtures, PHP reports overflow through a strict integer return
// or an intdiv argument. The graph must request replay before that error.
pub(super) fn stock(source: &str, cases: &Json) -> Json {
    let script = format!(
        r#"declare(strict_types=1);
        {source}
        foreach (json_decode($argv[1], true) as $args) {{
            try {{ $results[] = sample(...$args); }}
            catch (TypeError|ArithmeticError $e) {{ $results[] = "replay"; }}
        }}
        echo json_encode($results);"#
    );
    let php = Command::new("php")
        .args(["-n", "-r", &script, &cases.to_string()])
        .output()
        .unwrap();
    assert!(php.status.success() && php.stderr.is_empty(), "{php:?}");
    serde_json::from_slice(&php.stdout).unwrap()
}

fn compare(source: &str, cases: Json) {
    let (body, parameters) = parse(source);
    let graph = Graph::lower(&body, parameters).unwrap();
    let expected = stock(source, &cases);
    let actual: Vec<_> = cases
        .as_array()
        .unwrap()
        .iter()
        .map(|args| Machine::run(&graph, body.slots, args))
        .collect();
    assert_eq!(json!(actual), expected);
}

#[test]
fn nested_branches_and_inlined_returns_resume_at_their_own_join() {
    compare(
        r#"
        function choose(int $x): int {
            if ($x < 0) {
                if ($x < -5) { return 7; } else { return 3; }
            }
            return $x + 1;
        }
        function sample(int $x): int {
            if ($x === 0) { return 91; }
            if ($x > 1) { $y = 5; } else { $y = 9; }
            return choose($x) + $y;
        }"#,
        json!([[-7], [-2], [0], [1], [2], [i64::MAX]]),
    );
}

#[test]
fn counted_loop_zero_trip_back_edge_and_early_exit() {
    compare(
        r#"
        function sample(int $n): int {
            $sum = 0;
            for ($i = 1; $i <= $n; ++$i) {
                if ($i === 4) { return $sum; }
                $sum += $i;
            }
            return $sum + $i;
        }"#,
        json!([[-1], [0], [1], [3], [4], [9]]),
    );
}

#[test]
fn continue_fetches_a_new_row_and_skips_checked_work() {
    compare(
        r#"
        function sample(array $rows): array {
            $out = [];
            foreach ($rows as $x) {
                if (!is_int($x)) { continue; }
                if ($x < 0) { continue; }
                $out[] = $x + 1;
            }
            return $out;
        }"#,
        json!([[[]], [[null, 2, false, -1, 7]], [[3, "4", 5]]]),
    );
}

#[test]
fn checked_arithmetic_has_a_separate_replay_exit() {
    compare(
        r#"
        function sample(int $a, int $b): int {
            if ($a === 0) { return 9; }
            return intdiv($a * 2, $b);
        }"#,
        json!([[0, 0], [7, 3], [3, 0], [i64::MAX, 2], [i64::MIN / 2, -1]]),
    );
}

#[test]
fn verification_rejects_bad_edges_dead_blocks_and_unterminated_paths() {
    let (body, n) = parse("function sample(int $x): int { return $x + 1; }");
    let mut graph = Graph::lower(&body, n).unwrap();
    let End::Check { failure, .. } = graph.blocks[0].end else {
        panic!("expected checked addition")
    };
    assert!(matches!(graph.blocks[failure].end, End::Replay));
    // A checked result exists only on the success edge.
    graph.blocks[failure].end = End::Return(body.result);
    assert_eq!(graph.verify(&body, n), Err(Error::Undefined(1)));
    graph.blocks[failure].end = End::Open;
    assert_eq!(graph.verify(&body, n), Err(Error::Unterminated(failure)));
    graph.blocks[failure].end = End::Replay;
    let dead = graph.block();
    graph.blocks[dead].end = End::Replay;
    assert_eq!(graph.verify(&body, n), Err(Error::Unreachable(dead)));
    graph.blocks[0].end = End::Jump(dead + 1);
    assert_eq!(graph.verify(&body, n), Err(Error::BadTarget(dead + 1)));
}

#[test]
fn a_late_predecessor_can_invalidate_an_already_visited_use() {
    let (mut body, n) = parse(
        r#"
        function sample(int $x): int {
            if ($x < 0) { $y = 7; } else { $y = $x + 2 + 3; }
            return $y + 1;
        }"#,
    );
    Graph::lower(&body, n).unwrap();
    // Drop the parser's copy from the longer arm into the shared slot.
    let Step::Branch { no, .. } = &mut body.steps[0] else {
        panic!()
    };
    let Some(Step::Set { dest, .. }) = no.pop() else {
        panic!()
    };
    assert_eq!(Graph::lower(&body, n).err(), Some(Error::Undefined(dest)));
}

#[test]
fn zero_trip_path_cannot_read_a_body_local() {
    let (mut body, n) = parse(
        r#"
        function sample(int $n): int {
            for ($i = 0; $i < $n; ++$i) { $x = 5; }
            return $i;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    assert_eq!(Machine::run(&graph, body.slots, &json!([0])), json!(0));
    let Step::Loop { body: steps, .. } = &body.steps[0] else {
        panic!()
    };
    let Step::Set { dest, .. } = steps[0] else {
        panic!()
    };
    body.result = RegionResult::Integer(Value::Slot(dest));
    assert_eq!(Graph::lower(&body, n).err(), Some(Error::Undefined(dest)));
}

#[test]
fn tag_test_defines_payload_only_along_the_integer_edge() {
    let (mut body, n) = parse(
        r#"
        function sample(mixed $x): int {
            if (!is_int($x)) { return 0; }
            return $x + 2;
        }"#,
    );
    Graph::lower(&body, n).unwrap();
    let Step::Branch { yes, .. } = &mut body.steps[0] else {
        panic!()
    };
    let Step::Exit { value, .. } = &mut yes[0] else {
        panic!()
    };
    *value = Value::Slot(0);
    assert_eq!(Graph::lower(&body, n).err(), Some(Error::Undefined(0)));
}

#[test]
fn invalid_structured_edges_are_rejected_before_verification() {
    let (mut body, n) =
        parse("function sample(int $n): int { if ($n < 0) { return 7; } return $n; }");
    let Some(Step::Join { dest }) = body.steps.pop() else {
        panic!()
    };
    assert_eq!(Graph::lower(&body, n).err(), Some(Error::InvalidJoin(dest)));
    body.steps = vec![Step::Continue];
    assert_eq!(Graph::lower(&body, n).err(), Some(Error::OutsideLoop));
}

#[test]
fn inclusive_max_replays_even_when_the_body_would_return_immediately() {
    let (body, n) = parse(
        r#"
        function sample(int $n): int {
            for ($i = 0; $i <= $n; ++$i) { return 8; }
            return 5;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    for (limit, expected) in [(-1, json!(5)), (0, json!(8)), (i64::MAX, json!("replay"))] {
        assert_eq!(Machine::run(&graph, body.slots, &json!([limit])), expected);
    }
}

#[test]
fn string_length_and_mask_are_plain_but_byte_access_can_replay() {
    let (body, n) = parse(
        r#"
        function sample(string $s, int $i): int {
            if ($i < strlen($s)) { return ord($s[$i]) & 127; }
            return 0;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    let mut checks = graph.blocks.iter().filter_map(|block| match block.end {
        End::Check { operation, .. } => Some(operation),
        _ => None,
    });
    assert!(matches!(
        checks.next(),
        Some(Instruction::Step(Step::ReadString {
            offset: Some(_),
            ..
        }))
    ));
    assert!(checks.next().is_none());
}

#[test]
fn overflow_in_an_unused_intermediate_still_stops_native_execution() {
    let (body, n) = parse(
        r#"
        function sample(int $x): int {
            $unused = $x - 1;
            return 7;
        }"#,
    );
    let graph = Graph::lower(&body, n).unwrap();
    assert_eq!(Machine::run(&graph, body.slots, &json!([0])), json!(7));
    assert_eq!(
        Machine::run(&graph, body.slots, &json!([i64::MIN])),
        json!("replay")
    );
}

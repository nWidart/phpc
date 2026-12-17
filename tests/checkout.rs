use std::fs;
use std::process::Command;

fn compare(source: &str, expected_trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("entry.php"), source).unwrap();
    let stock = Command::new("php")
        .current_dir(dir.path())
        .args(["-n", "entry.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}\n{source}"
    );

    let run = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(dir.path())
        .env("PHPC_TRACE", "1")
        .args(["run", "entry.php"])
        .output()
        .unwrap();
    assert_eq!(run.status, stock.status, "{run:?}\n{source}");
    assert_eq!(
        String::from_utf8(run.stdout).unwrap(),
        String::from_utf8(stock.stdout).unwrap(),
        "{source}"
    );
    assert_eq!(
        String::from_utf8(run.stderr).unwrap(),
        expected_trace,
        "{source}"
    );
}

#[test]
fn comparisons_distinguish_less_equal_and_greater_at_expression_boundaries() {
    compare(
        r#"<?php
declare(strict_types=1);
function flags(int $x, int $y): int {
    $mask = 0;
    if ($x + 1 <   $y * 2) { $mask += 1; }
    if ($x + 1 <=  $y * 2) { $mask += 2; }
    if ($x + 1 >   $y * 2) { $mask += 4; }
    if ($x + 1 >=  $y * 2) { $mask += 8; }
    if ($x + 1 === $y * 2) { $mask += 16; }
    if ($x + 1 !== $y * 2) { $mask += 32; }
    return $mask;
}
var_dump(flags(-4, -1), flags(-3, -1), flags(-2, -1), flags(PHP_INT_MAX, 0));
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 native\n",
            "phpc_native_0 fallback\n",
        ),
    );
}

#[test]
fn nested_branches_define_the_result_without_evaluating_skipped_expressions() {
    compare(
        r#"<?php
declare(strict_types=1);
function guarded(int $n, int $d): int {
    if ($d === 0) {
        $result = $n;
    } else {
        if (intdiv($n, $d) < 0) {
            $result = intdiv($n, $d);
        } else {
            $result = $n + 1;
        }
    }
    return $result;
}
var_dump(guarded(5, 0), guarded(-7, 2), guarded(7, 2), guarded(PHP_INT_MAX, -1));
"#,
        &"phpc_native_0 native\n".repeat(4),
    );
}

#[test]
fn unqualified_intdiv_can_be_shadowed_in_a_namespace() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Shop;
function cost(int $x, int $y): int { return intdiv($x, $y); }
function intdiv(int $x, int $y): int { echo "override"; return $x + $y; }
var_dump(cost(7, 0));
"#,
        "",
    );
}

fn compare_checkout(calls: &str, expected_trace: &str) {
    const CHECKOUT: &str = r#"<?php
declare(strict_types=1);
function lineCost(int $qty, int $price, int $pack): int {
    if ($qty < 0) {
        $amount = $qty * $price;
    } else {
        $amount = intdiv($qty * $price, $pack);
    }
    return $amount;
}
function checkout(int $seed, array $items): int {
    $total = $seed;
    foreach ($items as $item) {
        $qty = $item['qty'];
        if ($qty !== 0) {
            $amount = lineCost($qty, $item['unit_price'], $item['pack']);
        } else {
            $amount = 0;
        }
        $total = $total * 2 + $amount;
    }
    return $total;
}
"#;
    compare(&format!("{CHECKOUT}{calls}"), expected_trace);
}

#[test]
fn foreach_inlines_conditional_calls_and_only_reads_taken_branches() {
    // Doubling the accumulator makes iteration order observable. The zero row
    // lacks both other fields and the negative row must skip division by zero.
    compare_checkout(
        r#"
$items = [
    'first' => ['qty' => 3, 'unit_price' => 5, 'pack' => -2],
    10 => ['qty' => 1],
    17 => ['qty' => 0],
    'last' => ['qty' => -2, 'unit_price' => 4, 'pack' => 0],
];
unset($items[10]);
var_dump(checkout(7, []), checkout(items: $items, seed: 1), $items);
var_dump(checkout(0, [['qty' => 1, 'unit_price' => PHP_INT_MIN, 'pack' => 1]]));
"#,
        "phpc_native_1 native\nphpc_native_1 native\nphpc_native_1 native\n",
    );
}

#[test]
fn late_arithmetic_failure_replays_the_loop_and_reports_original_php_frames() {
    compare_checkout(
        r#"
$first = ['qty' => 3, 'unit_price' => 5, 'pack' => 2];
$cases = [
    [1, 7, 0],
    [1, PHP_INT_MIN, -1],
    [2, PHP_INT_MAX, 2],
    [1, PHP_INT_MAX, 1],
];
foreach ($cases as [$qty, $price, $pack]) {
    try {
        checkout(0, [$first, ['qty' => $qty, 'unit_price' => $price, 'pack' => $pack]]);
        throw new Exception('expected arithmetic or type error');
    } catch (ArithmeticError | TypeError $e) {
        var_dump($e::class, $e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        concat!(
            // Zero divisor, MIN / -1 and an overflowing argument to intdiv.
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
            // Only the final addition overflows. Both leaves succeed on replay.
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 native\n",
        ),
    );
}

#[test]
fn missing_non_integer_and_scalar_offsets_replay_warnings_before_argument_checks() {
    compare_checkout(
        r#"
set_error_handler(function ($level, $message, $file, $line) {
    var_dump($level, $message, $file, $line);
});
foreach ([['qty' => 1, 'pack' => 2], ['qty' => 1, 'unit_price' => '5', 'pack' => 2], 42] as $row) {
    try {
        checkout(0, [$row]);
        throw new Exception('expected strict argument check');
    } catch (TypeError $e) {
        var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        "phpc_native_1 fallback\nphpc_native_1 fallback\nphpc_native_1 fallback\n",
    );
}

#[test]
fn references_and_array_access_remain_observable_only_in_php() {
    compare_checkout(
        r#"
$row = ['qty' => 1, 'unit_price' => 5, 'pack' => 1];
$price = 8;
$items = [['qty' => 2, 'unit_price' => &$price, 'pack' => 1]];
var_dump(checkout(0, [&$row]), checkout(0, $items));
$probe = new class($row) extends ArrayObject {
    public function offsetGet(mixed $key): mixed {
        echo "read $key\n";
        $GLOBALS['price']++;
        return parent::offsetGet($key);
    }
};
array_unshift($items, $probe);
var_dump(checkout(0, $items), $price, $items[1]);
"#,
        concat!(
            "phpc_native_1 fallback\nphpc_native_0 native\n",
            "phpc_native_1 fallback\nphpc_native_0 native\n",
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 native\n",
        ),
    );
}

#[test]
fn branch_locals_must_be_defined_on_every_path_and_returns_must_be_terminal() {
    // Each candidate starts a fresh prefix. A rejection must also exclude later().
    for body in [
        "if ($n > 0) { $x = 1; } return $x;",
        "if ($n > 0) { $x = 1; } else { $x = $x + 1; } return $x;",
        "if ($n > 0) { $x = 1; } else { if ($n < 0) { $x = 2; } } return $x;",
        "if ($n > 0) { return 1; } return $n + 2;",
        "if ($n == 0) { $x = 1; } else { $x = 2; } return $x;",
    ] {
        compare(
            &format!(
                r#"<?php
declare(strict_types=1);
function candidate(int $n): int {{ {body} }}
function later(int $n): int {{ return $n + 2; }}
set_error_handler(function ($level, $message, $file, $line) {{ var_dump($message, $line); }});
try {{ var_dump(candidate(0)); }} catch (TypeError $e) {{ echo $e->getMessage(); }}
var_dump(candidate(1), later(2));
"#
            ),
            "",
        );
    }
}

#[test]
fn foreach_requires_read_only_rows_and_cannot_define_locals_for_an_empty_input() {
    for body in [
        "foreach ($items as $item) { $last = $item['qty']; } return $last;",
        "foreach ($items as $item) { $total += $item; } return $total;",
        "foreach ($items as $item) { $total += $item['qty']; } return $item['qty'];",
        "foreach ($items as &$item) { $total += $item['qty']; } return $total;",
        "foreach ($items as $item) { $item['qty'] += 1; $total += $item['qty']; } return $total;",
        "foreach ($items as $item) { $total += $item['not-an-id']; } return $total;",
    ] {
        compare(
            &format!(
                r#"<?php
declare(strict_types=1);
function candidate(array $items): int {{ $total = 0; {body} }}
set_error_handler(function ($level, $message) {{ echo $message; }});
foreach ([[], [['qty' => 3, 'not-an-id' => 7]]] as $items) {{
    try {{ var_dump(candidate($items)); }} catch (TypeError $e) {{ echo $e->getMessage(); }}
}}
"#
            ),
            "",
        );
    }
}

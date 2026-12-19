use std::fs;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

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
        "{stock:?}"
    );
    let run = phpc()
        .current_dir(dir.path())
        .env("PHPC_TRACE", "1")
        .args(["run", "entry.php"])
        .output()
        .unwrap();
    assert_eq!(run.status, stock.status, "{run:?}");
    assert_eq!(
        String::from_utf8(run.stdout).unwrap(),
        String::from_utf8(stock.stdout).unwrap()
    );
    assert_eq!(String::from_utf8(run.stderr).unwrap(), expected_trace);
}

#[test]
fn same_line_callbacks_dispatch_distinct_bodies_in_call_order() {
    compare(
        r#"<?php
declare(strict_types=1);
$add = static fn(int $x): int => $x + 3; $scale = function (int $x): int { return $x * 3; };
var_dump(array_map($scale, [2, -3]), array_map($add, [2, -3]));
var_dump(array_map(fn(int $x): int => $x - 5, [7, 0]));
var_dump(array_reduce([2, 5], static function (int $sum, int $x): int { return $sum + $x; }, 0));
"#,
        concat!(
            "phpc_native_1 native\nphpc_native_1 native\n",
            "phpc_native_0 native\nphpc_native_0 native\n",
            "phpc_native_2 native\nphpc_native_2 native\n",
            "phpc_native_3 native\nphpc_native_3 native\n",
        ),
    );
}

#[test]
fn named_arguments_reflection_and_overflow_keep_zend_frames_and_lines() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Billing;
$difference = static function (int $left, int $right): int {
    return $left
        - $right;
};
$product = fn(int $left, int $right): int =>
    $left * $right;
foreach ([$difference, $product] as $op) {
    $r = new \ReflectionFunction($op);
    var_dump($r->isClosure(), $r->isStatic(), $r->getFileName(), $r->getStartLine(),
        $r->getEndLine(), $r->getNumberOfParameters(), (string) $r->getReturnType());
    var_dump($op(right: 3, left: 14), $r->invoke('7', 2));
    foreach (['7', PHP_INT_MIN] as $left) {
        try { var_dump($op($left, 2)); }
        catch (\TypeError $e) {
            var_dump($e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
        }
    }
}
var_dump(__LINE__);
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_1 native\nphpc_native_1 native\nphpc_native_1 fallback\n",
        ),
    );
}

#[test]
fn read_only_captures_keep_their_creation_value_and_survive_rebinding() {
    compare(
        r#"<?php
declare(strict_types=1);
$rate = 3;
$explicit = function (int $units) use ($rate): int { return $units * $rate; };
$rate = 5;
$implicit = static fn(int $units): int => $units * $rate;
$rate = 99;
$owner = new stdClass;
$bound = $explicit->bindTo($owner);
foreach ([$explicit, $bound, $implicit] as $price) {
    $r = new ReflectionFunction($price);
    var_dump($r->getClosureUsedVariables(), $r->getClosureThis() === $owner, $r->getNumberOfParameters());
    var_dump($price(units: 4));
    try { var_dump($price(PHP_INT_MAX)); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString()); }
}
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_1 native\nphpc_native_1 fallback\n",
        ),
    );
}

#[test]
fn non_integer_captures_replay_before_arithmetic_even_for_numeric_strings() {
    for rate in ["'6'", "2.5", "'invalid'"] {
        compare(
            &format!(
                r#"<?php
declare(strict_types=1);
$rate = {rate};
$explicit = static function (int $units) use ($rate): int {{ return $units * $rate; }};
$implicit = fn(int $units): int => $units * $rate;
$rate = 7;
foreach ([$explicit, $implicit] as $price) {{
    try {{ var_dump($price(3)); }}
    catch (TypeError $e) {{ var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString()); }}
}}
"#
            ),
            "phpc_native_0 fallback\nphpc_native_1 fallback\n",
        );
    }
}

#[test]
fn references_capture_writes_this_and_effects_stay_in_zend() {
    compare(
        r#"<?php
declare(strict_types=1);
$rate = 3;
$reference = function (int $x) use (&$rate): int { return $x * $rate; };
$write = function (int $x) use ($rate): int { $rate += $x; return $rate; };
$overwrite = function (int $x) use ($rate): int { $rate = $x + 1; return $rate; };
$update = fn(int $x): int => $rate += $x;
$property = fn(int $x): int => $this->rate * $x;
$bound = $property->bindTo((object) ['rate' => 11]);
$effect = static function (int $x): int { echo "called $x\n"; return $x + 1; };
$global = static fn(int $x): int => $GLOBALS['calls'] += $x;
$calls = 0;
foreach ([5, 9] as $rate) {
    var_dump($reference(2), $write(2), $overwrite(2), $update(2), $rate);
    var_dump($bound(2), $effect(2), $global(2), $calls);
}
"#,
        "",
    );
}

#[test]
fn missing_parameter_or_return_types_stay_in_zend() {
    compare(
        r#"<?php
declare(strict_types=1);
$a = function ($x): int { return $x + 1; };
$b = fn($x): int => $x + 1;
$c = static function (int $x) { return $x + 1; };
$d = static fn(int $x) => $x + 1;
var_dump($a(1), $b(1), $c(PHP_INT_MAX), $d(PHP_INT_MAX));
"#,
        "",
    );
}

#[test]
fn missing_implicit_capture_warns_once_at_the_original_read() {
    compare(
        r#"<?php
declare(strict_types=1);
set_error_handler(static function ($level, $message, $file, $line) {
    var_dump($level, $message, $line);
});
$a = fn(int $x): int => $x +
    $missing;
$missing = 12;
var_dump($a(5));
$factor = 6;
$adjust = -7;
$b = fn(): int => $factor * 3 + $adjust;
var_dump((new ReflectionFunction($b))->getClosureUsedVariables(), $b());
"#,
        "phpc_native_0 fallback\nphpc_native_1 native\n",
    );
}

#[test]
fn no_partial_lowering_of_arrows() {
    compare(
        r#"<?php
declare(strict_types=1);
$ternary = fn(int $x): int => $x + 1 ? 3 : 4;
$dynamic = fn(int $x): int => $x + 1 + abs($x);
$bit = fn(int $x): int => $x + 1 ^ 7;
var_dump($ternary(-1), $dynamic(-5), $bit(3));
"#,
        "",
    );
}

#[test]
fn reference_parameters_returns_and_non_integer_signatures_stay_in_zend() {
    compare(
        r#"<?php declare(strict_types=1);
$x = 3;
$arg = function (int &$x): int { return $x * 2; };
$arrow = fn(int &$x): int => $x + 2;
$result = function &(int $n): int { $v = $n + 1; return $v; };
$alias =& $result($x);
$nullable = fn(?int $n): int => $n + 1;
$optional = fn(int $n = 2): int => $n + 1;
$mixed = function (mixed $n): int { if (\is_int($n)) { return $n + 1; } return 0; };
var_dump($arg($x), $arrow($x), $alias, $nullable(null), $optional(), $mixed(4));
"#,
        "",
    );
}

#[test]
fn closure_instances_share_code_but_keep_their_own_captures() {
    compare(
        r#"<?php declare(strict_types=1);
class Factory {
    public function make(int $delta): Closure {
        return fn(int $x): int => ($x + $delta) * $delta;
    }
}
$factory = new Factory;
$a = $factory->make(3);
$b = $factory->make(7);
$copy = $a;
var_dump($a === $copy, $a === $b, (new ReflectionFunction($a))->getClosureThis() === $factory);
var_dump(call_user_func_array($b, ['x' => 1]), $copy->__invoke(2));
"#,
        "phpc_native_0 native\nphpc_native_0 native\n",
    );
}

#[test]
fn undefined_captures_and_imported_null_preserve_warning_timing_and_replay() {
    compare(
        r#"<?php declare(strict_types=1);
namespace Demo;
use const PHP_INT_MAX as null;
set_error_handler(static function ($level, $message, $file, $line) {
    var_dump($level, $message, $line);
});
$block = function (int $x) use ($missing): int {
    $value = $x + $missing;
    return $value + 1;
};
$arrow = fn(int $x): int => $x +
    $missing;
echo "created\n";
var_dump($block(2), $arrow(2));
"#,
        "phpc_native_0 fallback\nphpc_native_1 fallback\n",
    );
}

#[test]
fn same_line_inspection_distinguishes_positions_and_respects_the_cost_model() {
    let source = r#"<?php declare(strict_types=1);
$callbacks = [fn(int $x): int => $x + 1, fn(int $x): int => ((($x * 3 + 4) & 7) + 1) * 2];
"#;
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("entry.php");
    fs::write(&file, source).unwrap();
    let inspect = |cost| {
        let out = phpc()
            .env("PHPC_COST_MODEL", cost)
            .arg("inspect")
            .arg(&file)
            .output()
            .unwrap();
        assert!(out.status.success(), "{out:?}");
        serde_json::from_slice::<Vec<serde_json::Value>>(&out.stdout).unwrap()
    };
    let full = inspect("0");
    assert_eq!(full.len(), 2);
    for (entry, (pos, _)) in full.iter().zip(source.match_indices("fn(")) {
        assert_eq!(entry["function"], format!("{{closure}}@2:{pos}"));
    }
    let selected = inspect("1");
    assert_eq!(selected.len(), 1);
    assert_eq!(selected[0]["function"], full[1]["function"]);
}

#[test]
fn nested_arguments_and_captured_loop_bounds_replay_the_complete_body() {
    compare(
        r#"<?php declare(strict_types=1);
$n = 3;
$divide = fn(int $x): int => \intdiv(($x + $n), $x) * $n;
$sum = function (int $x) use ($n): int {
    $s = 0;
    for ($i = 0; $i < $n; ++$i) { $s += $x; }
    return $s;
};
var_dump($divide(2), $sum(2));
try { $divide(0); } catch (DivisionByZeroError $e) { var_dump($e->getMessage(), $e->getLine()); }
try { $sum(PHP_INT_MAX); } catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\n",
            "phpc_native_0 fallback\nphpc_native_1 fallback\n",
        ),
    );
}

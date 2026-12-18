use serde_json::{Value, json};
use std::fs;
use std::process::{Command, Output};

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn run(cmd: &mut Command) -> Output {
    let output = cmd.output().unwrap();
    assert!(output.status.success(), "{cmd:?}: {output:?}");
    output
}

fn compare(source: &str, trace: &str) -> Vec<Value> {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::write(dir.join("main.php"), source).unwrap();
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "main.php"]));
    assert!(stock.stderr.is_empty(), "{stock:?}");
    let build = run(Command::new(PHPC)
        .current_dir(dir)
        .env("PHPC_ANALYSIS", "1")
        .args(["build", "main.php", "out"]));
    let out = run(Command::new("php")
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["-n", "-d", "extension=out/native.so", "out/main.php"]));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(String::from_utf8(out.stderr).unwrap(), trace);
    std::str::from_utf8(&build.stderr)
        .unwrap()
        .lines()
        .filter(|s| s.starts_with('{'))
        .map(|s| serde_json::from_str(s).unwrap())
        .collect()
}

#[test]
fn guarded_counted_loop_proves_independent_updates_across_an_inlined_call() {
    let report = compare(
        r#"<?php declare(strict_types=1);
function weight(int $i): int {
    if ($i === 3) { return 11; }
    return $i * 2;
}
function balance(int $n): int {
    if ($n > 100) { return 0; }
    $sum = 5;
    $debit = 20;
    $bonus = 0;
    for ($i = 1; $i <= $n; ++$i) {
        $sum += $i;
        $cost = weight($i);
        $debit -= $cost;
        $points = $i & 3;
        $bonus += $points;
    }
    return $sum + $debit + $bonus;
}
var_dump(balance(PHP_INT_MIN), balance(0), balance(3), balance(100), balance(101));
"#,
        &"phpc_native_1 native\n".repeat(5),
    );
    assert_eq!(report.len(), 2);
    assert_eq!(report[0]["checked"], 1);
    assert_eq!(report[1]["checked"], 0, "{}", report[1]);
    // The inlined multiply, three updates and two additions after the loop.
    assert_eq!(report[1]["proven"].as_object().unwrap().len(), 6);
}

#[test]
fn scalar_foreach_proves_masked_sums_and_differences() {
    let report = compare(
        r#"<?php declare(strict_types=1);
function masked(array $rows): int {
    $credit = 10;
    $debit = 30;
    foreach ($rows as $item) {
        $credit += $item & 255;
        $fee = $item & 7;
        $debit -= $fee;
    }
    return $credit + $debit;
}
var_dump(masked([]), masked([PHP_INT_MIN, -1, 0, PHP_INT_MAX]), masked([3, '7']));
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
    assert_eq!(report.len(), 1);
    assert_eq!(report[0]["checked"], 0, "{}", report[0]);
    assert_eq!(report[0]["proven"].as_object().unwrap().len(), 3);
}

#[test]
fn dependent_updates_multiply_and_conditional_overwrite_replay_on_overflow() {
    let report = compare(
        r#"<?php declare(strict_types=1);
function coupled(int $n, int $seed): int {
    if ($n > 46) { return 0; }
    $a = $seed & 1;
    $b = 1;
    for ($i = 0; $i < $n; ++$i) {
        $a += $b;
        $b += $a;
    }
    return $b;
}
function doubleValue(int $n): int {
    if ($n > 63) { return 0; }
    $value = 1;
    for ($i = 0; $i < $n; ++$i) { $value *= 2; }
    return $value;
}
function resetBalance(array $rows, int $seed): int {
    $balance = 0;
    foreach ($rows as $item) {
        $balance -= 1;
        if ($item === 1) { $balance = $seed; }
    }
    return $balance;
}
var_dump(coupled(45, 1), doubleValue(62), resetBalance([0, 1], PHP_INT_MIN));
// On trip 46 the first addition overflows with seed 1, the second with seed 0.
foreach ([
    fn()=>coupled(46, 1),
    fn()=>coupled(46, 0),
    fn()=>doubleValue(63),
    fn()=>resetBalance([1, 0], PHP_INT_MIN),
] as $f) {
    try {
        $f();
        throw new Exception('expected an overflowing return');
    } catch (TypeError $e) { echo $e->getMessage(); }
}
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\nphpc_native_2 native\n",
            "phpc_native_0 fallback\nphpc_native_0 fallback\n",
            "phpc_native_1 fallback\nphpc_native_2 fallback\n",
        ),
    );
    assert_eq!(report.len(), 3);
    for (kernel, checks) in report.iter().zip([2, 1, 1]) {
        assert_eq!(kernel["proven"], json!({}), "{kernel}");
        assert_eq!(kernel["checked"], checks, "{kernel}");
    }
}

#[test]
fn exit_bounds_include_initial_values_when_only_zero_trips_overflow() {
    let report = compare(
        r#"<?php declare(strict_types=1);
function descending(int $n): int {
    if ($n > 10) { return 0; }
    $high = 9223372036854775807;
    $offset = 1;
    for ($i = 0; $i < $n; ++$i) {
        $high -= 1;
        $offset -= 1;
    }
    return $high + $offset;
}
var_dump(descending(1), descending(10));
try { descending(0); } catch (TypeError $e) { echo $e->getMessage(); }
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
    assert_eq!(report.len(), 1);
    // Both decrements are safe. Only the final addition needs a check.
    assert_eq!(report[0]["checked"], 1);
}

#[test]
fn masked_state_is_bounded_across_rows_and_early_returns_keep_their_own_checks() {
    let report = compare(
        r#"<?php declare(strict_types=1);
function checksum(array $rows, int $seed): int {
    $hash = 0;
    $sum = 0;
    $count = 0;
    foreach ($rows as $item) {
        $hash = ($hash * 3 + ($item & 255)) & 255;
        $sum += $hash;
        if ($item < 0) { return $seed + $sum; }
        $count += 1;
    }
    return $sum + $count;
}
var_dump(checksum([], PHP_INT_MAX), checksum([255, 0, 3], 0));
var_dump(checksum([1, -2, 'not reached'], 4));
try { checksum([255, -1], PHP_INT_MAX); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
    assert_eq!(report.len(), 1);
    // Only the early return uses an unrestricted seed.
    assert_eq!(report[0]["checked"], 1);
    assert_eq!(report[0]["proven"].as_object().unwrap().len(), 5);
}

#[test]
fn late_overflow_keeps_the_unsafe_update_checked_alongside_safe_updates() {
    let report = compare(
        r#"<?php declare(strict_types=1);
function late(int $n): int {
    if ($n > 3) { return 0; }
    $fee = 0;
    $total = 9223372036854775805;
    $paid = 0;
    for ($i = 0; $i < $n; ++$i) {
        $fee += $i;
        $total += 1;
        $paid -= 2;
    }
    return $total;
}
var_dump(late(0), late(2));
try { late(3); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
    assert_eq!(report.len(), 1);
    assert_eq!(report[0]["checked"], 1);
    assert_eq!(report[0]["proven"].as_object().unwrap().len(), 2);
}

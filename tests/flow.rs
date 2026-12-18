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
fn nested_branches_can_return_on_every_path_without_a_trailing_return() {
    compare(
        r#"<?php
declare(strict_types=1);
function quotient(int $n, int $d): int {
    if ($d < 1) {
        if ($d === 0) { return $n; } else { return $d; }
    } else {
        return intdiv($n, $d);
    }
}
var_dump(quotient(PHP_INT_MIN, -1), quotient(PHP_INT_MAX, 0), quotient(-7, 2));
"#,
        &"phpc_native_0 native\n".repeat(3),
    );
}

#[test]
fn only_continuing_arms_need_to_define_locals_at_a_join() {
    compare(
        r#"<?php
declare(strict_types=1);
function adjust(int $x, int $d): int {
    if ($d === 0) {
        return $x;
    } else {
        $base = intdiv($x, $d);
    }
    if ($base < 0) {
        $delta = $base + 1;
    } else {
        return $base;
    }
    return $delta * 2;
}
var_dump(adjust(7, 0), adjust(-9, 2), adjust(0, 1), adjust(PHP_INT_MAX, 1));
"#,
        &"phpc_native_0 native\n".repeat(4),
    );
}

#[test]
fn counted_loop_returns_before_the_update_and_skips_the_epilogue() {
    compare(
        r#"<?php
declare(strict_types=1);
function prefix(int $n, int $stop, int $seed): int {
    $sum = $seed;
    for ($i = 1; $i <= $n; ++$i) {
        if ($i === $stop) { return $sum; }
        $sum += $i;
    }
    return $sum + 10;
}
var_dump(prefix(0, 1, 7), prefix(3, 1, PHP_INT_MAX), prefix(3, 3, 7), prefix(3, 4, 7));
"#,
        &"phpc_native_0 native\n".repeat(4),
    );
}

#[test]
fn foreach_returns_before_unreachable_rows_but_replays_an_earlier_overflow() {
    compare(
        r#"<?php
declare(strict_types=1);
function untilZero(array $values): int {
    $sum = 0;
    foreach ($values as $value) {
        if ($value === 0) { return $sum; }
        $sum += $value;
    }
    return $sum - 1;
}
var_dump(untilZero([]), untilZero([2, 3]), untilZero([PHP_INT_MAX, 0, 1, 'bad']));
try {
    untilZero([PHP_INT_MAX, 1, 0]);
    throw new Exception('expected an overflowing return');
} catch (TypeError $e) {
    var_dump($e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
}
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 native\n",
            "phpc_native_0 fallback\n",
        ),
    );
}

#[test]
fn inlined_returns_resume_the_callers_expression_and_replay_original_frames() {
    compare(
        r#"<?php
declare(strict_types=1);
function stepAway(int $x): int {
    if ($x > 0) { return $x + 1; }
    return $x - 1;
}
function fold(array $values): int {
    $result = 0;
    foreach ($values as $value) {
        $result = $result * 10 + stepAway($value) * 2;
    }
    return $result;
}
function spread(int $n): int {
    $result = 0;
    for ($x = 1; $x <= $n; ++$x) {
        $result += stepAway($x) - stepAway(0 - $x);
    }
    return $result;
}
var_dump(fold([1, 0, 3, -2]), spread(3));
foreach ([PHP_INT_MAX, PHP_INT_MIN] as $last) {
    try {
        fold([2, $last]);
        throw new Exception('expected overflow in stepAway');
    } catch (TypeError $e) {
        var_dump($e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        concat!(
            "phpc_native_1 native\nphpc_native_2 native\n",
            // On replay Zend calls the leaf once per row, including the failing row.
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
        ),
    );
}

#[test]
fn null_exit_narrows_the_remaining_path_and_preserves_strict_argument_checks() {
    compare(
        r#"<?php
declare(strict_types=1);
function increment(?int $x): int {
    if ($x === null) { return -7; }
    return $x + 1;
}
var_dump(increment(null), increment(0), increment(PHP_INT_MIN), increment(PHP_INT_MAX - 1));
foreach ([PHP_INT_MAX, '3'] as $x) {
    try {
        increment($x);
        throw new Exception('expected a type error');
    } catch (TypeError $e) {
        var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        // The string fails the PHP parameter check before any native dispatch.
        &format!(
            "{}phpc_native_0 fallback\n",
            "phpc_native_0 native\n".repeat(4)
        ),
    );
}

#[test]
fn not_null_guard_narrows_only_the_taken_arm() {
    compare(
        r#"<?php
declare(strict_types=1);
function difference(int $base, ?int $x): int {
    if ($x !== null) { return $base - $x; }
    return $base;
}
var_dump(difference(9, null), difference(9, -3), difference(0, PHP_INT_MAX), difference(-1, PHP_INT_MIN));
"#,
        &"phpc_native_0 native\n".repeat(4),
    );
}

#[test]
fn unproven_nullable_arithmetic_stays_in_zend() {
    compare(
        r#"<?php
declare(strict_types=1);
function unguarded(?int $x): int { return $x + 1; }
function wrongPath(?int $x): int {
    if ($x !== null) { return $x; }
    return $x + 2;
}
function afterJoin(?int $x): int {
    $offset = 0;
    if ($x !== null) { $offset = $x; }
    return $x + $offset;
}
foreach ([null, 3] as $x) {
    var_dump(unguarded($x), wrongPath($x), afterJoin($x));
}
"#,
        "",
    );
}

#[test]
fn incomplete_initialization_and_observable_effects_stay_in_zend() {
    compare(
        r#"<?php
declare(strict_types=1);
function partial(int $x): int {
    if ($x < 0) {
        $result = -1;
        return $result;
    } else {
        if ($x > 0) { $result = $x; }
    }
    return $result;
}
function noisy(int $x): int {
    if ($x < 0) { echo "negative\n"; return -1; }
    return $x + 1;
}
set_error_handler(function ($level, $message, $file, $line) { var_dump($message, $line); });
var_dump(partial(-1), partial(1), noisy(-1), noisy(1));
try {
    partial(0);
    throw new Exception('expected undefined local');
} catch (TypeError $e) {
    var_dump($e->getMessage(), $e->getLine());
}
"#,
        "",
    );
}

#[test]
fn imported_null_and_zero_iteration_paths_cannot_prove_an_integer() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Example;
function uncertain(?int $x, int $n): int {
    for ($i = 0; $i < $n; ++$i) {
        if ($x === null) { return 1; }
    }
    return $x + 5;
}
const Other = 42;
use const Example\Other as null;
function aliased(?int $x): int {
    if ($x === null) { return 1; }
    return $x + 2;
}
var_dump(uncertain(\null, 0), aliased(42), aliased(\null));
"#,
        "",
    );
}

#[test]
fn infer_integers_after_mixed_and_untyped_guards_without_coercion() {
    compare(
        r#"<?php declare(strict_types=1);
function priced(mixed $n, $fee): int {
    if (!is_int($n)) { return -1; }
    if (\is_int($fee)) { $extra = $fee * 2; } else { $extra = 10; }
    return $n + $extra;
}
foreach ([3, '3', 3.0, null, false, [], new stdClass] as $n) {
    var_dump(priced($n, 2), priced(3, $n));
}
try { priced(PHP_INT_MAX, 1); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
"#,
        &("phpc_native_0 native\n".repeat(14) + "phpc_native_0 fallback\n"),
    );
}

#[test]
fn mixed_join_shadowed_predicates_and_unchecked_bounds_stay_dynamic() {
    compare(
        r#"<?php declare(strict_types=1);
function joined(mixed $x): int {
    if (is_int($x)) { $n = 1; } else { $n = 2; }
    return $x + $n;
}
function maybeLimit(mixed $x): int {
    if (is_int($x)) { $n = 1; } else { $n = 2; }
    for ($i=0; $i<$x; ++$i) { $n += $i; }
    return $n;
}
function custom($x) { echo 'effect'; return true; }
use function custom as is_int;
function shadowed(mixed $x): int {
    if (!is_int($x)) { return -1; }
    return $x + 2;
}
var_dump(joined("3"), maybeLimit("2"), shadowed("3"));
"#,
        "",
    );
}

#[test]
fn disabled_is_int_replays_a_user_replacement() {
    let dir = tempfile::tempdir().unwrap();
    fs::write(
        dir.path().join("entry.php"),
        r#"<?php declare(strict_types=1);
function checked(mixed $x): int {
    if (!\is_int($x)) { return -1; }
    return $x + 2;
}
function checkedUnion(int|string $x): int {
    if (!\is_int($x)) { return -1; }
    return $x + 2;
}
var_dump(checked(9), checkedUnion(9));
"#,
    )
    .unwrap();
    fs::write(
        dir.path().join("run.php"),
        r#"<?php
function is_int($n) { echo "override"; return false; }
require $argv[1];
"#,
    )
    .unwrap();
    let build = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(dir.path())
        .args(["build", "entry.php", "out"])
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    let run = |entry: &str, flags: &[&str]| {
        Command::new("php")
            .current_dir(dir.path())
            .env("PHPC_TRACE", "1")
            .args(["-n", "-d", "disable_functions=is_int"])
            .args(flags)
            .args(["run.php", entry])
            .output()
            .unwrap()
    };
    let stock = run("entry.php", &[]);
    let native = run("out/main.php", &["-d", "extension=out/native.so"]);
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    assert_eq!(native.stdout, stock.stdout);
    assert_eq!(native.status, stock.status);
    assert_eq!(
        native.stderr,
        b"phpc_native_0 fallback\nphpc_native_1 fallback\n"
    );
}

#[test]
fn nullable_union_and_mixed_guards_refine_different_slots_in_a_method() {
    compare(
        r#"<?php declare(strict_types=1);
namespace App;
final class Result {
    public function score(int|null $base, mixed $extra): int {
        if ($base === \null) { return -1; }
        if (\is_int($extra)) { return $base + $extra; }
        return $base - 1;
    }
}
$r = new Result;
var_dump($r->score(null, 1), $r->score(2, 0), $r->score(2, '0'));
"#,
        &"phpc_native_0 native\n".repeat(3),
    );
}

#[test]
fn guarded_unions_keep_zend_validation_and_replay_overflow() {
    compare(
        r#"<?php declare(strict_types=1);
function price(int|string $n, string|int $fee): int {
    if (!is_int($n)) { return -1; }
    if (\is_int($fee)) { $extra = $fee * 2; } else { $extra = 10; }
    return $n + $extra;
}
var_dump(price(3, 2), price('3', 2), price(3, '2'), price('abc', 0));
foreach ([false, null, 3.0, [], new stdClass, PHP_INT_MAX] as $n) {
    try { var_dump(price($n, 1)); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
}
"#,
        &("phpc_native_0 native\n".repeat(4) + "phpc_native_0 fallback\n"),
    );
}

#[test]
fn namespaced_union_requires_the_global_predicate() {
    compare(
        r#"<?php declare(strict_types=1);
namespace App;
function qualified(string|int $x): int {
    if (\is_int($x)) { return $x + 1; }
    return 0;
}
function local(int|string $x): int {
    if (is_int($x)) { return $x + 1; }
    return 0;
}
function is_int($x) { echo 'local'; return false; }
var_dump(qualified(2), qualified('2'), local(2));
"#,
        &"phpc_native_0 native\n".repeat(2),
    );
}

#[test]
fn union_arithmetic_requires_proof_on_every_incoming_edge() {
    compare(
        r#"<?php declare(strict_types=1);
function unchecked(int|string $x): int { return $x + 1; }
function joined(int|string $x): int {
    if (\is_int($x)) { $n = 1; } else { $n = 2; }
    return $x + $n;
}
function wider(int|string|bool $x): int {
    if (!\is_int($x)) { return 0; }
    return $x + 1;
}
var_dump(unchecked('2'), joined('2'), wider(false));
"#,
        "",
    );
}

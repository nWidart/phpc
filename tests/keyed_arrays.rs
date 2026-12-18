use std::fs;
use std::process::Command;

const NATIVE: &str = "phpc_native_0 native\n";
const FALLBACK: &str = "phpc_native_0 fallback\n";

fn compare(source: &str, trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("main.php"), source).unwrap();
    let stock = Command::new("php")
        .current_dir(dir.path())
        .args(["-n", "main.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let run = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(dir.path())
        .env("PHPC_TRACE", "1")
        .args(["run", "main.php"])
        .output()
        .unwrap();
    assert_eq!(run.status, stock.status, "{run:?}");
    // PHP permits arbitrary bytes in string keys.
    assert_eq!(run.stdout, stock.stdout);
    assert_eq!(String::from_utf8(run.stderr).unwrap(), trace);
}

#[test]
fn guarded_map_keeps_key_bytes_order_and_append_position_after_filtering() {
    compare(
        r#"<?php declare(strict_types=1);
function scale(mixed $xs): array {
    $out = [];
    foreach ($xs as $key => $x) {
        if (is_int($x)) { $out[$key] = $x * 2; }
    }
    return $out;
}
$xs = ['05' => 1, '5' => 2, -8 => 3, "a\0\xff" => 4, '' => -1, '+5' => 7,
       55 => 6, 90 => '7', 100 => null, true, 1.5, [], new stdClass()];
unset($xs[55]);
foreach ([$xs, [-7 => 1, -3 => 2], [], [4, false, 0, 3], [PHP_INT_MAX => 9]] as $xs) {
    $out = scale($xs);
    $copy = $out;
    try { $out[] = 9; } catch (Error $e) { echo $e->getMessage(), "\n"; }
    var_dump($copy, $out, serialize($xs));
}
"#,
        &NATIVE.repeat(5),
    );
}

#[test]
fn keyed_array_replays_unguarded_nonintegers_references_and_late_overflow() {
    compare(
        r#"<?php declare(strict_types=1);
function bump(array $xs): array {
    $out = [];
    foreach ($xs as $k => $x) { $out[$k] = $x + 1; }
    return $out;
}
$n = 4;
foreach ([['a' => 1, 12 => 7], [1, 'x' => '5'], [1, 'x' => &$n],
          [1, 'x' => PHP_INT_MAX], [1, 'x' => []], ['ok' => -5]] as $xs) {
    try { var_dump(bump($xs)); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
}
var_dump($n);
"#,
        &format!("{NATIVE}{}{NATIVE}", FALLBACK.repeat(4)),
    );
}

#[test]
fn iterable_method_refines_the_else_branch_and_visits_a_generator_once() {
    compare(
        r#"<?php declare(strict_types=1);
final class Normalize {
    public function values(iterable $xs): array {
        $out = [];
        foreach ($xs as $k => $x) {
            if (!\is_int($x)) { $out[$k] = 0; }
            else { $out[$k] = $x * 3; }
        }
        return $out;
    }
}
function rows() {
    echo "start\n";
    yield 'a' => 2;
    echo "middle\n";
    yield 'a' => '2';
    yield 11 => 3;
    echo "end\n";
}
$f = new Normalize();
$n = 9;
foreach ([['a' => false, 9 => 4], rows(), [1, &$n], [1, PHP_INT_MAX], [4, 2.5]] as $xs) {
    var_dump($f->values($xs));
}
"#,
        &format!("{NATIVE}{}{NATIVE}", FALLBACK.repeat(3)),
    );
}

#[test]
fn untyped_packed_filter_replays_objects_and_scalar_warnings_then_recovers() {
    compare(
        r#"<?php declare(strict_types=1);
function collect($xs): array {
    $out = [];
    foreach ($xs as $x) {
        if (is_int($x)) { $out[] = $x + 2; }
        else { $out[] = -1; }
    }
    return $out;
}
set_error_handler(function ($level, $message, $file, $line) {
    var_dump($level, $message, basename($file), $line);
    return true;
});
$text = '8';
foreach ([[8 => 4, 's' => '8', 3.5], (object)['a' => 4, 'b' => '2'], null, 2,
          [1, &$text], [null, 8]] as $xs) {
    var_dump(collect($xs));
}
"#,
        &format!("{NATIVE}{}{NATIVE}", FALLBACK.repeat(4)),
    );
}

#[test]
fn mutable_aliases_computed_keys_effects_and_unproven_values_stay_in_zend() {
    compare(
        r#"<?php declare(strict_types=1);
function mutated(array $xs): array {
    $out = [];
    foreach ($xs as $k => $x) { $k = 9; $out[$k] = $x; }
    return $out;
}
function aliased(array $xs): array {
    $out = [];
    foreach ($xs as $k => $k) { $out[$k] = 1; }
    return $out;
}
function reused(array $xs, int $k): array {
    $out = [];
    foreach ($xs as $k => $x) { $out[$k] = $x; }
    return $out;
}
function computed(array $xs): array {
    $out = [];
    foreach ($xs as $k => $x) { $out[$k + 1] = $x; }
    return $out;
}
function effect(array $xs): array {
    $out = [];
    foreach ($xs as $k => $x) { echo $k, "\n"; $out[$k] = $x; }
    return $out;
}
function joined(array $xs): array {
    $out = [];
    foreach ($xs as $k => $x) {
        if (is_int($x)) { $out[$k] = 1; }
        $out[$k] = $x + 1;
    }
    return $out;
}
$xs = [3 => 2, 8 => 7];
var_dump(mutated($xs), aliased($xs), reused($xs, 4), computed($xs), effect($xs), joined([1, '3']));
"#,
        "",
    );
}

#[test]
fn keyed_and_automatic_indices_use_php_overwrite_and_append_rules() {
    compare(
        r#"<?php declare(strict_types=1);
function pairs(array $xs): array {
    $out = [];
    foreach ($xs as $k => $v) {
        $out[$k] = $v;
        $out[] = $v * 2;
    }
    return $out;
}
foreach ([[1, 2, 3], [-8 => 4, -7 => 5], ['07' => 6, 0 => 2], [PHP_INT_MAX => 5], []] as $xs) {
    try { var_dump(pairs($xs)); }
    catch (Error $e) { var_dump($e->getMessage(), $e->getLine()); }
}
"#,
        &(NATIVE.repeat(3) + FALLBACK + NATIVE),
    );
}

#[test]
fn nested_row_guards_cannot_refine_the_other_edge() {
    compare(
        r#"<?php declare(strict_types=1);
function nested(array $xs, int $mode): array {
    $out = [];
    foreach ($xs as $k => $x) {
        if ($mode > 0) {
            if (is_int($x)) { $out[$k] = $x + 1; }
        } else {
            $out[$k] = $x * 2;
        }
    }
    return $out;
}
var_dump(nested(['4', 9], 0), nested(['4', 9], 1));
"#,
        "",
    );
}

#[test]
fn imported_and_namespaced_predicates_keep_php_side_effects() {
    compare(
        r#"<?php declare(strict_types=1);
namespace Demo;
function is_int($value) { echo "local\n"; return true; }
function mapped(array $items): array {
    $out = [];
    foreach ($items as $k => $v) {
        if (is_int($v)) { $out[$k] = $v + 1; }
    }
    return $out;
}
var_dump(mapped(['8', 3]));
"#,
        "",
    );
    compare(
        r#"<?php declare(strict_types=1);
use function custom as is_int;
function custom($value) { echo "import\n"; return true; }
class Transform {
    public static function mapped(array $items): array {
        $out = [];
        foreach ($items as $k => $v) {
            if (is_int($v)) { $out[$k] = $v + 1; }
        }
        return $out;
    }
}
var_dump(Transform::mapped(['8', 3]));
"#,
        "",
    );
}

#[test]
fn disabled_predicate_replays_once_and_unconditional_map_stays_native() {
    let dir = tempfile::tempdir().unwrap();
    fs::write(
        dir.path().join("entry.php"),
        r#"<?php declare(strict_types=1);
function mapped(mixed $items): array {
    $out = [];
    foreach ($items as $k => $v) {
        if (\is_int($v)) { $out[$k] = $v + 1; }
    }
    return $out;
}
function plain(mixed $items): array {
    $out = [];
    foreach ($items as $k => $v) { $out[$k] = $v + 1; }
    return $out;
}
var_dump(mapped(['8', 3]), plain([9, 3]));
"#,
    )
    .unwrap();
    fs::write(
        dir.path().join("call.php"),
        r#"<?php
function is_int($x) { echo "check ", $x, "\n"; return true; }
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
            .args(["call.php", entry])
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
        b"phpc_native_0 fallback\nphpc_native_1 native\n"
    );
}

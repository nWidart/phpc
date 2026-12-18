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
    assert_eq!(
        String::from_utf8(run.stdout).unwrap(),
        String::from_utf8(stock.stdout).unwrap()
    );
    assert_eq!(String::from_utf8(run.stderr).unwrap(), trace);
}

#[test]
fn foreach_packs_sparse_inputs_and_returns_independent_lists() {
    compare(
        r#"<?php declare(strict_types=1);
function scale(array $xs, int $factor): array {
    $out = [];
    foreach ($xs as $x) { $out[] = $x * $factor; }
    return $out;
}
$xs = [12 => 7, 'sale' => -4, -2 => 0, '07' => 7];
$first = scale($xs, 3);
$copy = $first;
$second = scale($xs, 3);
$first[0] = 100;
$second[] = 42;
$empty = scale([], 3);
$empty[] = 5;
var_dump($xs, $first, $copy, $second, $empty, scale([], 3));
"#,
        &NATIVE.repeat(4),
    );
}

#[test]
fn partial_lists_replay_overflow_references_and_type_errors_before_recovery() {
    compare(
        r#"<?php declare(strict_types=1);
function scale(array $xs, int $factor): array {
    $out = [];
    foreach ($xs as $x) { $out[] = $x * $factor; }
    return $out;
}
$n = 6;
foreach ([[1, PHP_INT_MAX, 3], [1, &$n, 3], [1, '4', 3], [1, 2.5, 3],
          [1, [], 3], [1, 2, 3]] as $xs) {
    try { var_dump(scale($xs, 2)); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
}
var_dump($n);
"#,
        &(FALLBACK.repeat(5) + NATIVE),
    );
}

#[test]
fn method_filters_rows_and_replays_missing_key_warning_once_at_the_original_line() {
    compare(
        r#"<?php declare(strict_types=1);
final class Cart {
    public function totals(array $rows): array {
        $totals = [];
        foreach ($rows as $row) {
            if ($row['qty'] > 0) {
                $line = $row['qty'] * $row['price'];
                $totals[] = $line;
            }
        }
        return $totals;
    }
}
set_error_handler(function ($level, $msg, $file, $line) {
    var_dump($level, $msg, basename($file), $line);
    return true;
});
$cart = new Cart;
$good = ['qty' => 3, 'price' => 7];
var_dump($cart->totals([['qty' => 0], $good, ['qty' => -1], $good]));
var_dump($cart->totals([$good, ['qty' => 2], $good]));
var_dump($cart->totals([['qty' => -1]]));
"#,
        &format!("{NATIVE}{FALLBACK}{NATIVE}"),
    );
}

#[test]
fn counted_method_handles_zero_trips_growth_and_late_overflow() {
    compare(
        r#"<?php declare(strict_types=1);
class Series {
    public static function multiples(int $n, int $step): array {
        $values = [];
        for ($i = 0; $i < $n; ++$i) {
            $values[] = $i * $step;
        }
        return $values;
    }
}
var_dump(Series::multiples(0, 7), Series::multiples(-1, 7));
$long = Series::multiples(4097, -3);
var_dump(array_is_list($long), count($long), $long === range(0, -12288, -3));
var_dump(Series::multiples(4, PHP_INT_MAX), Series::multiples(3, 5));
"#,
        &(NATIVE.repeat(3) + FALLBACK + NATIVE),
    );
}

#[test]
fn output_aliases_keyed_writes_early_exits_and_effects_stay_in_zend() {
    compare(
        r#"<?php declare(strict_types=1);
function keyed(array $xs): array {
    $out = [];
    foreach ($xs as $x) { $out[$x] = $x + 1; }
    return $out;
}
function aliased(array $xs): array {
    $out = [];
    $alias =& $out;
    foreach ($xs as $x) { $out[] = $x; $alias[] = 0; }
    return $out;
}
function byReference(array $xs): array {
    $out = [];
    foreach ($xs as $x) { $out[] =& $x; }
    return $out;
}
function early(array $xs): array {
    $out = [];
    foreach ($xs as $x) {
        if ($x < 0) { return $out; }
        $out[] = $x;
    }
    return $out;
}
function logged(array $xs): array {
    $out = [];
    foreach ($xs as $x) { echo $x, "\n"; $out[] = $x; }
    return $out;
}
$xs = [5, -1, 5];
var_dump(keyed($xs), aliased($xs), byReference($xs), early($xs), logged($xs));
"#,
        "",
    );
}

#[test]
fn repeated_late_replay_releases_partial_lists() {
    compare(
        r#"<?php declare(strict_types=1);
function doubleAll(array $values): array {
    $out = [];
    foreach ($values as $v) { $out[] = $v * 2; }
    return $out;
}
ini_set('memory_limit', '16M');
$values = array_fill(0, 16384, 1);
$values[] = PHP_INT_MAX;
for ($i = 0; $i < 80; ++$i) {
    $result = doubleAll($values);
    if (count($result) !== 16385 || !is_float($result[16384])) throw new Exception();
}
echo "ok\n";
"#,
        &FALLBACK.repeat(80),
    );
}

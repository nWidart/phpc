use std::fs;
use std::process::{Command, Output};
use tempfile::tempdir;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn run(cmd: &mut Command) -> Output {
    let output = cmd.output().unwrap();
    assert!(output.status.success(), "{cmd:?}: {output:?}");
    output
}

fn compare(source: &str, trace: &str) {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    fs::write(dir.join("main.php"), source).unwrap();
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "main.php"]));
    assert!(stock.stderr.is_empty(), "{stock:?}");
    let out = run(Command::new(PHPC)
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["run", "main.php"]));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(String::from_utf8(out.stderr).unwrap(), trace);
}

#[test]
fn literal_keys_and_computed_integer_offsets_are_integer_operands() {
    compare(
        r#"<?php declare(strict_types=1);
function price(int $i, array $a): int {
    $base = $a['unit-cost'] * $a["qty"] + $a[''];
    return $base - $a[7] + $a[$i * 2 + 1];
}
$a = ['unit-cost' => 17, 'qty' => 3, '' => 5, 7 => 11, 1 => 13, -3 => 19];
var_dump(price(0, $a), price(-2, $a), $a);
"#,
        &"phpc_native_0 native\n".repeat(2),
    );
}

#[test]
fn literal_and_parameter_keys_follow_php_numeric_string_rules() {
    compare(
        r#"<?php declare(strict_types=1);
function digits(array $a): int {
    return $a['1'] + 10 * $a["01"] + 100 * $a['-1'] + 1000 * $a["+1"];
}
function lookup(string $key, array $a): int { return $a[$key]; }
$a = [1 => 2, '01' => 3, -1 => 4, '+1' => 5, '' => 6, 'a-b' => 7,
      PHP_INT_MAX => 8, '9223372036854775808' => 9, "a\0b" => 10, 'a' => 11];
var_dump(digits($a));
foreach (['1', '01', '-1', '+1', '', 'a-b', (string) PHP_INT_MAX, '9223372036854775808', "a\0b"] as $key) {
    var_dump(lookup($key, $a));
}
var_dump(lookup('1', [20, 21]));
"#,
        &("phpc_native_0 native\n".to_owned() + &"phpc_native_1 native\n".repeat(10)),
    );
}

#[test]
fn missing_and_non_integer_reads_replay_with_original_diagnostics() {
    compare(
        r#"<?php declare(strict_types=1);
function readKey(array $a, string $key): int {
    $value = $a[$key];
    return $value;
}
set_error_handler(function ($level, $message, $file, $line) {
    var_dump($level, $message, basename($file), $line);
    return true;
});
$n = 23;
foreach ([[], ['k' => null], ['k' => '42'], ['k' => false], ['k' => 2.5],
          ['k' => []], ['k' => new stdClass], ['k' => &$n], ['k' => 17]] as $a) {
    try { var_dump(readKey($a, 'k')); }
    catch (TypeError $e) { var_dump($e->getMessage(), basename($e->getFile()), $e->getLine()); }
}
var_dump($n);
"#,
        &("phpc_native_0 fallback\n".repeat(8) + "phpc_native_0 native\n"),
    );
}

#[test]
fn coalescing_defaults_apply_only_to_missing_and_null_entries() {
    compare(
        r#"<?php declare(strict_types=1);
function literal(array $a): int { return $a['n'] ?? 5; }
function scaled(array $a, string $key): int { return 3 * ($a[$key] ?? 0) + 1; }
$n = 9;
foreach ([[], ['n' => null], ['n' => 0], ['n' => -7], ['n' => &$n], ['n' => '4'], ['n' => false]] as $a) {
    try { var_dump(literal($a)); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
    var_dump(scaled($a, 'n'));
}
var_dump(scaled([1 => 7], '01'), scaled([1 => 7], '1'));
"#,
        &("phpc_native_0 native\nphpc_native_1 native\n".repeat(4)
            + &"phpc_native_0 fallback\nphpc_native_1 fallback\n".repeat(3)
            + &"phpc_native_1 native\n".repeat(2)),
    );
}

#[test]
fn untaken_branches_skip_reads_and_replay_throws_once_at_the_missing_key() {
    compare(
        r#"<?php declare(strict_types=1);
function selectValue(array $a, string $key): int {
    if ($a['enabled'] === 0) { return 0; }
    if ($a[$key] > 0) { return $a['amount']; }
    return 1;
}
set_error_handler(function ($level, $message, $file, $line) {
    throw new ErrorException($message, 0, $level, $file, $line);
});
var_dump(selectValue(['enabled' => 0], 'missing'));
var_dump(selectValue(['enabled' => 1, 'x' => 0, 'amount' => 'bad'], 'x'));
foreach ([['enabled' => 1], ['enabled' => 1, 'x' => 2]] as $a) {
    try { selectValue($a, 'x'); throw new Exception("expected a missing key warning"); }
    catch (ErrorException $e) {
        var_dump($e->getMessage(), $e->getSeverity(), basename($e->getFile()), $e->getLine(),
            array_column($e->getTrace(), 'function'));
    }
}
var_dump(selectValue(['enabled' => 1, 'x' => 2, 'amount' => 12], 'x'));
"#,
        &("phpc_native_0 native\n".repeat(2)
            + &"phpc_native_0 fallback\n".repeat(2)
            + "phpc_native_0 native\n"),
    );
}

#[test]
fn replay_preserves_warning_handler_effects_before_the_next_read() {
    compare(
        r#"<?php declare(strict_types=1);
function total(array $a): int {
    $first = $a['first'];
    return $first + $a['second'];
}
$n = 10;
$a = ['second' => &$n];
set_error_handler(function ($level, $message, $file, $line) use (&$n) {
    var_dump($message, $line);
    ++$n;
    return true;
});
var_dump(total($a), $n);
"#,
        "phpc_native_0 fallback\n",
    );
}

#[test]
fn both_offset_and_value_arithmetic_check_overflow() {
    compare(
        r#"<?php declare(strict_types=1);
function increment(array $a, int $i): int {
    return $a[$i + 1] + 1;
}
set_error_handler(function ($level, $message, $file, $line) {
    var_dump($level, $message, basename($file), $line);
    return true;
});
var_dump(increment([PHP_INT_MAX => PHP_INT_MAX - 1], PHP_INT_MAX - 1));
var_dump(increment([PHP_INT_MIN => 41], PHP_INT_MAX));
try {
    increment([1 => PHP_INT_MAX], 0);
    throw new Exception("expected overflow");
} catch (TypeError $e) {
    var_dump($e->getMessage(), $e->getLine());
}
"#,
        "phpc_native_0 native\nphpc_native_0 fallback\nphpc_native_0 fallback\n",
    );
}

#[test]
fn writes_effects_multiple_arrays_and_non_literal_defaults_stay_in_zend() {
    compare(
        r#"<?php declare(strict_types=1);
function writeKey(array $a): int { $a['n'] = 7; return $a['n']; }
function updateKey(array $a, string $key): int { $a[$key] += 3; return $a[$key]; }
function noisy(array $a): int { echo "reading\n"; return $a['n'] + 1; }
function combine(array $a, array $b): int { return $a['n'] + $b['n']; }
function supplied(array $a, int $d): int { return $a['n'] ?? $d; }
function computed(array $a): int { return $a['n'] ?? 2 + 3; }
function lazy(array $a): int { return $a['n'] ?? sideEffect(); }
function sideEffect() { echo "default\n"; return 11; }
$a = ['n' => 2];
var_dump(writeKey($a), updateKey($a, 'n'), noisy($a), combine($a, ['n' => 6]), $a);
var_dump(supplied([], 8), computed([]), lazy($a), lazy([]));
"#,
        "",
    );
}

#[test]
fn numeric_boundaries_and_binary_keys_keep_their_identity() {
    compare(
        r#"<?php declare(strict_types=1);
function at(array $a, string $key): int { return $a[$key] ?? -1; }
function boundary(array $a): int {
    return $a['-9223372036854775808'] + $a['-9223372036854775809'] + $a['-0'] + $a['é"'];
}
$keys = ['0', '-0', '00', ' 0', '0 ', '0.0', '0e0', "0\0", 'é"', "\xff",
    '-9223372036854775808', '-9223372036854775809', '9223372036854775807', '9223372036854775808'];
$a = array_flip($keys);
foreach ($keys as $key) { var_dump(at($a, $key)); }
var_dump(boundary($a), at($a, 'absent'));
$n = null;
var_dump(at(['0' => &$n], '0'));
"#,
        &("phpc_native_0 native\n".repeat(14)
            + "phpc_native_1 native\nphpc_native_0 native\nphpc_native_0 fallback\n"),
    );
}

#[test]
fn loops_check_each_access_and_preserve_unhandled_warnings() {
    compare(
        r#"<?php declare(strict_types=1);
function sumPrefix(array $a, int $n): int {
    $s = 0;
    for ($i = 0; $i < $n; ++$i) { $s += $a[$i]; }
    return $s;
}
function weighted(array $a): int {
    $s = 0;
    foreach ($a as $v) { $s += $v * $a['weight']; }
    return $s;
}
var_dump(sumPrefix([], 0), sumPrefix([1, 2, 'unused'], 2), sumPrefix([3], 3));
try { sumPrefix([1, PHP_INT_MAX], 2); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
var_dump(weighted([]), weighted(['weight' => 2, 4]), weighted([1]));
"#,
        &("phpc_native_0 native\n".repeat(2)
            + &"phpc_native_0 fallback\n".repeat(2)
            + &"phpc_native_1 native\n".repeat(2)
            + "phpc_native_1 fallback\n"),
    );
}

#[test]
fn methods_and_guarded_indices_replay_only_on_the_taken_path() {
    compare(
        r#"<?php declare(strict_types=1);
function guarded(array $a, mixed $k): int {
    if (!is_int($k)) { return -1; }
    return $a[$k] + 1;
}
class Price {
    public function __construct(private int $fee) {}
    public function total(array $a, string $label): int {
        return $this->fee + ($a[$label] ?? -2);
    }
    public static function first(array $a, string $s): int { return $a[ord($s[0])] + 1; }
}
var_dump(guarded([], '1'), guarded([9], 0), guarded(['9'], 0));
$p = new Price(3);
var_dump($p->total([], 'x'), $p->total(['x' => 9], 'x'), $p->total(['x' => '9'], 'x'));
var_dump(Price::first([255 => 5], "\xff"), Price::first([], 'x'));
"#,
        &("phpc_native_0 native\n".repeat(2)
            + "phpc_native_0 fallback\n"
            + &"phpc_native_1 native\n".repeat(2)
            + "phpc_native_1 fallback\nphpc_native_2 native\nphpc_native_2 fallback\n"),
    );
}

#[test]
fn coercions_escapes_and_ambiguous_defaults_stay_in_zend() {
    compare(
        r#"<?php declare(strict_types=1);
function dynamic(array $a, mixed $k): int { return $a[$k]; }
function nullable(array $a, ?int $k): int { return $a[$k]; }
function escaped(array $a): int { return $a["a\0b"]; }
function interpolated(array $a, string $k): int { return $a["$k!"]; }
function precedence(array $a): int { return 1 + $a['x'] ?? 5; }
function octal(array $a): int { return $a[010] ?? 011; }
function byRef(array &$a): int { return $a[1]; }
function arrayBound(array $a): int {
    for ($i = 0; $i < $a; ++$i) { return $a[1]; }
    return 0;
}
$a = [1 => 4, '' => 5, "a\0b" => 6, 'x!' => 7];
var_dump(dynamic($a, true), dynamic($a, 1.5), nullable($a, null), escaped($a), interpolated($a, 'x'));
var_dump(precedence([]), octal([]), byRef($a), arrayBound($a));
"#,
        "",
    );
}

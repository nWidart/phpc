use std::fs;
use std::process::{Command, Output};
use tempfile::tempdir;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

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
    let out = run(phpc()
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["run", "main.php"]));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(String::from_utf8(out.stderr).unwrap(), trace);
}

#[test]
fn lengths_and_unsigned_bytes_are_integer_operands() {
    compare(
        r#"<?php declare(strict_types=1);
function width(string $s): int { return strlen($s); }
function pair(string $a, int $i, string $b): int {
    return strlen($a) - strlen($b) + ord($a[$i]) * 256 + ord($b[$i]);
}
foreach (["", "\0", "a\0b", "é🦀"] as $s) { var_dump(width($s)); }
foreach ([0, 1, 2, 3] as $i) { var_dump(pair("\xff\0\x80Z", $i, "é🦀")); }
"#,
        &("phpc_native_0 native\n".repeat(4) + &"phpc_native_1 native\n".repeat(4)),
    );
}

#[test]
fn direct_and_cached_lengths_drive_byte_loops() {
    compare(
        r#"<?php declare(strict_types=1);
function weighted(string $s): int {
    $sum = 0;
    for ($i = 0; $i < strlen($s); ++$i) {
        $sum += ord($s[$i]) * ($i + 1);
    }
    return $sum;
}
function classify(string $s): int {
    $n = strlen($s);
    $high = 0;
    $low = 0;
    for ($i = 0; $i < $n; ++$i) {
        $byte = ord($s[$i]);
        if ($byte >= 128) { $high += $byte; } else { $low += $byte + 1; }
    }
    return $high * 3 - $low;
}
foreach (["", "\0", "A\0B\x7f\x80\xff", "é🦀", implode('', array_map('chr', range(0, 255)))] as $s) {
    var_dump(weighted($s), classify($s));
}
"#,
        &"phpc_native_0 native\nphpc_native_1 native\n".repeat(5),
    );
}

#[test]
fn untaken_reads_stay_native_and_byte_arithmetic_replays_on_overflow() {
    compare(
        r#"<?php declare(strict_types=1);
function addByte(string $s, int $i, int $seed): int {
    if ($i >= strlen($s)) { return $seed; }
    return $seed + ord($s[$i]);
}
var_dump(addByte("", 0, PHP_INT_MAX), addByte("\xff", 0, PHP_INT_MAX - 255));
try {
    addByte("\xff", 0, PHP_INT_MAX - 254);
    throw new Exception("expected overflow");
} catch (TypeError $e) {
    var_dump($e->getMessage(), $e->getLine());
}
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn negative_and_out_of_bounds_offsets_replay_at_the_original_line() {
    compare(
        r#"<?php declare(strict_types=1);
function byteAt(string $s, int $i): int {
    return ord($s[$i]);
}
set_error_handler(function ($level, $message, $file, $line) {
    var_dump($level, $message, basename($file), $line);
    return true;
});
$s = "\x80\0\xff";
// -1 and -3 are valid in PHP, but still require replay.
foreach ([0, 2, -1, -3, -4, 3, PHP_INT_MIN, PHP_INT_MAX] as $i) {
    var_dump(byteAt($s, $i));
}
var_dump(byteAt("", 0), byteAt($s, 1));
"#,
        &("phpc_native_0 native\n".repeat(2)
            + &"phpc_native_0 fallback\n".repeat(7)
            + "phpc_native_0 native\n"),
    );
}

#[test]
fn loop_bound_does_not_prove_offsets_into_another_string() {
    compare(
        r#"<?php declare(strict_types=1);
function combine(string $a, string $b): int {
    $total = 0;
    for ($i = 0; $i < strlen($a); ++$i) {
        $total += ord($a[$i]) + ord($b[$i]);
    }
    return $total;
}
set_error_handler(function ($level, $message, $file, $line) {
    throw new ErrorException($message, 0, $level, $file, $line);
});
try {
    combine("abc", "ab");
    throw new Exception("expected an offset warning");
} catch (ErrorException $e) {
    var_dump($e->getMessage(), $e->getSeverity(), basename($e->getFile()), $e->getLine(),
        array_column($e->getTrace(), 'function'));
}
var_dump(combine("ab", "abc"));
"#,
        "phpc_native_0 fallback\nphpc_native_0 native\n",
    );
}

#[test]
fn packed_loop_inlines_a_linked_string_and_index_helper_in_one_dispatch() {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    let src = dir.join("src");
    fs::create_dir(&src).unwrap();
    fs::write(
        src.join("main.php"),
        r#"<?php declare(strict_types=1);
function checksum(string $s): int {
    $sum = 0;
    for ($i = 0; $i < strlen($s); ++$i) {
        $sum += \Bytes\score($s, $i);
    }
    return $sum;
}
require __DIR__.'/score.php';
var_dump(checksum("A\0\x80\xffé"));
"#,
    )
    .unwrap();
    fs::write(
        src.join("score.php"),
        r#"<?php declare(strict_types=1);
namespace Bytes;
function score(string $text, int $index): int {
    $byte = \ord($text[$index]);
    if ($byte === 0) { return \strlen($text); }
    return $byte * ($index + 1);
}
"#,
    )
    .unwrap();
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "src/main.php"]));
    assert!(stock.stderr.is_empty(), "{stock:?}");
    run(phpc()
        .current_dir(dir)
        .args(["pack", "src/main.php", "bundle", "score.php"]));
    fs::remove_dir_all(src).unwrap();
    let out = run(phpc()
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["exec", "bundle"]));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(
        String::from_utf8(out.stderr).unwrap(),
        "phpc_native_0 native\n"
    );
}

#[test]
fn unsupported_operations_and_parameter_writes_stay_in_zend() {
    compare(
        r#"<?php declare(strict_types=1);
function whole(string $s): int { return \ord($s); }
function slice(string $s): int { return \strlen(\substr($s, 1)); }
function appendByte(string $s): int { $s .= "!"; return \strlen($s); }
function overwrite(string $s, int $i): int { $s[$i] = "Z"; return \ord($s[$i]); }
function replaceText(string $s, string $t): int { $s = $t; return \strlen($s); }
$s = "abc";
var_dump(whole($s), slice($s), appendByte($s), overwrite($s, 1), replaceText($s, ""), $s);
"#,
        "",
    );
}

#[test]
fn zend_validates_string_arguments_and_rejects_non_string_operands() {
    compare(
        r#"<?php declare(strict_types=1);
function width(string $s): int { return strlen($s); }
function forwardInt(int $n): int { return width($n); }
function dynamicWidth(mixed $s): int { return \strlen($s); }
function wrongWidth(int $n): int { return \strlen($n); }
function arrayByte(array $a, int $i): int { return \ord($a[$i]); }
foreach ([42, null, [], new stdClass] as $v) {
    foreach (['width', 'dynamicWidth'] as $name) {
        try { var_dump($name($v)); }
        catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
    }
}
foreach (['forwardInt', 'wrongWidth'] as $name) {
    try { var_dump($name(42)); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
}
var_dump(dynamicWidth("abc"), arrayByte(["A"], 0));
"#,
        "",
    );
}

#[test]
fn imported_functions_shadow_unqualified_byte_builtins() {
    compare(
        r#"<?php declare(strict_types=1);
use function customLength as StrLen;
use function customByte as Ord;
function width(string $s): int { return strlen($s); }
function byteAt(string $s, int $i): int { return ord($s[$i]); }
function customLength($s) { echo "length\n"; return 71; }
function customByte($s) { echo "byte\n"; return 73; }
var_dump(width("abc"), byteAt("abc", 1));
"#,
        "",
    );
}

#[test]
fn disabled_builtins_replay_user_replacements_in_reusable_builds() {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    fs::write(
        dir.join("main.php"),
        r#"<?php declare(strict_types=1);
function bump(int $n): int { return $n + 1; }
function score(string $s, int $i): int { return \strlen($s) + \ord($s[$i]); }
function forward(string $s): int { return score($s, 1); }
var_dump(bump(forward("ab")));
"#,
    )
    .unwrap();
    fs::write(
        dir.join("run.php"),
        r#"<?php
if (!function_exists('strlen')) {
    function strlen($s) { echo "length($s)\n"; return 71; }
}
if (!function_exists('ord')) {
    function ord($s) { echo "byte($s)\n"; return 73; }
}
require $argv[1];
"#,
    )
    .unwrap();
    run(phpc().current_dir(dir).args(["build", "main.php", "out"]));
    let traces = ["", "strlen", "ord"].map(|disabled| {
        let invoke = |compiled: bool| {
            let mut php = Command::new("php");
            php.current_dir(dir)
                .args(["-n", "-d", &format!("disable_functions={disabled}")]);
            if compiled {
                php.args(["-d", "extension=out/native.so"])
                    .env("PHPC_TRACE", "1");
            }
            run(php
                .arg("run.php")
                .arg(if compiled { "out/main.php" } else { "main.php" }))
        };
        let stock = invoke(false);
        let out = invoke(true);
        assert!(stock.stderr.is_empty(), "{stock:?}");
        assert_eq!(out.stdout, stock.stdout, "{disabled}");
        String::from_utf8(out.stderr).unwrap()
    });
    // Disabling either builtin must leave unrelated integer code native.
    let replay = "phpc_native_2 fallback\nphpc_native_1 fallback\nphpc_native_0 native\n";
    assert_eq!(
        traces,
        [
            "phpc_native_2 native\nphpc_native_0 native\n",
            replay,
            replay
        ]
    );
}

#[test]
fn mutable_or_non_integer_loop_limits_are_never_hoisted() {
    compare(
        r#"<?php declare(strict_types=1);
function shrink(string $s): int {
    $n = strlen($s);
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) {
        if ($i === 0) { $n -= 2; }
        $sum += ord($s[$i]);
    }
    return $sum;
}
function numeric(string $s): int {
    $sum = 0;
    for ($i = 0; $i < $s; ++$i) { $sum += $i; }
    return $sum;
}
var_dump(shrink("abcdef"), numeric("5"));
"#,
        "",
    );
}

#[test]
fn independent_functions_and_methods_allow_class_imports_and_propagate_string_slots() {
    compare(
        r#"<?php declare(strict_types=1);
use DateTime as Clock;
echo "before\n";
function remaining(string $s, int $n): int { return $n - StrLen($s); }
class Scanner {
    private function at(int $i, string $s): int { return ord($s[$i]); }
    public function sum(string $s): int {
        $sum = 0;
        for ($i = 0; $i < strlen($s); $i++) {
            $sum += $this->at($i, $s);
        }
        return $sum;
    }
}
var_dump(remaining("é", 5), (new Scanner)->sum("a\xff\0"));
"#,
        "phpc_native_0 native\nphpc_native_2 native\n",
    );
}

#[test]
fn grouped_function_imports_and_namespaced_overrides_are_not_builtins() {
    compare(
        r#"<?php declare(strict_types=1);
namespace {
    use Custom\{Thing, function width as STRLEN, function code as Ord};
    class Reader {
        public function local(string $s): int { return strlen($s) + ord($s[0]); }
        public function absolute(string $s): int { return \strlen($s) + \ord($s[0]); }
    }
    var_dump((new Reader)->local("abc"), (new Reader)->absolute("abc"));
}
namespace Custom {
    function width($s) { echo "length\n"; return 100; }
    function code($s) { echo "byte\n"; return 123; }
}
"#,
        "phpc_native_0 native\n",
    );
    compare(
        r#"<?php declare(strict_types=1);
namespace Test;
function width(string $s): int { return strlen($s); }
function strlen($s) { echo "called\n"; return 741; }
var_dump(width("abc"));
"#,
        "",
    );
}

#[test]
fn string_loop_bound_is_not_a_parameter_for_the_static_call_gate() {
    compare(
        r#"<?php declare(strict_types=1);
class Callee {
    public static function at(string $s, int $i): int { return \ord($s[$i]); }
}
class Caller {
    public function sum(string $s): int {
        $n = strlen($s);
        $sum = 0;
        for ($i = 0; $i < $n; ++$i) { $sum += \Callee::at($s, $i); }
        return $sum;
    }
    public function counted(int $n, string $s): int {
        $sum = 0;
        for ($i = 0; $i < $n; ++$i) { $sum += \Callee::at($s, $i); }
        return $sum;
    }
}
var_dump((new Caller)->sum("xy"), (new Caller)->counted(2, "ab"));
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_1 native\n",
    );
}

#[test]
fn profile_selects_an_observed_byte_scan_and_preserves_a_cold_arrow() {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    fs::write(
        dir.join("main.php"),
        r#"<?php declare(strict_types=1);
function first(string $s, int $i): int { return ord($s[$i]); }
$cold = static fn(int $x): int => $x + 1;
var_dump(first("a\xff", (int)$argv[1]));
if ($argc > 2) { var_dump($cold(4)); }
"#,
    )
    .unwrap();
    run(phpc()
        .current_dir(dir)
        .args(["profile", "main.php", "counts", "--", "0"]));
    let build =
        run(phpc()
            .current_dir(dir)
            .args(["build", "--profile", "counts", "main.php", "out"]));
    let decisions: Vec<serde_json::Value> = String::from_utf8(build.stderr)
        .unwrap()
        .lines()
        .map(|s| serde_json::from_str(s).unwrap())
        .collect();
    assert_eq!(decisions.len(), 2);
    assert_eq!(decisions[0]["reason"], "observed");
    assert_eq!(decisions[1]["reason"], "unobserved");
    for (offset, trace) in [("1", "native"), ("-1", "fallback")] {
        let stock = run(Command::new("php")
            .current_dir(dir)
            .args(["-n", "main.php", offset, "cold"]));
        let out = run(Command::new("php")
            .current_dir(dir)
            .env("PHPC_TRACE", "1")
            .args([
                "-n",
                "-d",
                "extension=out/native.so",
                "out/main.php",
                offset,
                "cold",
            ]));
        assert_eq!(out.stdout, stock.stdout);
        assert!(stock.stderr.is_empty());
        assert_eq!(out.stderr, format!("phpc_native_0 {trace}\n").as_bytes());
    }
}

#[test]
fn signed_remainder_keeps_php_precedence_zero_errors_and_minimum_integer() {
    compare(
        r#"<?php declare(strict_types=1);
function remainder(int $x, int $y): int { return $x % $y; }
function update(int $x, int $y): int {
    $r = $x;
    $r %= $y;
    return $r * 3 % 5 + $r % 2 * 7;
}
foreach ([PHP_INT_MIN, -17, 0, 17, PHP_INT_MAX] as $x) {
    foreach ([-7, -1, 1, 7] as $y) {
        var_dump(remainder($x,$y), update($x,$y));
    }
}
foreach (['remainder', 'update'] as $fn) {
    try { $fn(7, 0); } catch (DivisionByZeroError $e) { echo $e->getMessage(), $e->getLine(); }
}
"#,
        &("phpc_native_0 native\nphpc_native_1 native\n".repeat(20)
            + "phpc_native_0 fallback\nphpc_native_1 fallback\n"),
    );
}

#[test]
fn streaming_adler32_matches_php_hash_and_proves_carried_bounds() {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    fs::write(dir.join("sum.php"), include_str!("../examples/adler32.php")).unwrap();
    let build = run(Command::new(PHPC)
        .current_dir(dir)
        .env("PHPC_ANALYSIS", "1")
        .args(["build", "sum.php", "out"]));
    let report: serde_json::Value = serde_json::from_slice(&build.stderr).unwrap();
    assert_eq!(report["effects"]["uses_strlen"], true);
    assert_eq!(report["effects"]["uses_ord"], true);
    assert_eq!(report["checked"], 0);
    assert_eq!(report["proven"].as_object().unwrap().len(), 4);
    let path = dir.join("input");
    for len in [0, 1, 65535, 65536, 65537, 196765] {
        let bytes: Vec<_> = (0..len).map(|i| (i * 37) as u8).collect();
        fs::write(&path, bytes).unwrap();
        let oracle = run(Command::new("php").current_dir(dir).args([
            "-n",
            "-r",
            r#"echo hash_file("adler32","input"), PHP_EOL;"#,
        ]));
        let result = run(Command::new("php")
            .current_dir(dir)
            .env("PHPC_TRACE", "1")
            .args(["-n", "-d", "extension=out/native.so", "out/main.php"])
            .stdin(fs::File::open(&path).unwrap()));
        assert_eq!(result.stdout, oracle.stdout);
        let trace = String::from_utf8(result.stderr).unwrap();
        assert_eq!(trace.is_empty(), len == 0);
        assert!(
            trace.lines().all(|l| l == "phpc_native_0 native"),
            "{trace}"
        );
    }
}

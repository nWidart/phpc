use std::fs;
use std::process::Command;

fn compare(source: &str, default_trace: &str, selected_trace: &str) {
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

    for (cost, trace) in [("0", default_trace), ("1", selected_trace)] {
        let out = Command::new(env!("CARGO_BIN_EXE_phpc"))
            .current_dir(dir.path())
            .env("PHPC_COST_MODEL", cost)
            .env("PHPC_TRACE", "1")
            .args(["run", "main.php"])
            .output()
            .unwrap();
        assert_eq!(out.status, stock.status, "{out:?}");
        assert_eq!(out.stdout, stock.stdout, "cost model {cost}");
        assert_eq!(
            String::from_utf8(out.stderr).unwrap(),
            trace,
            "cost model {cost}"
        );
    }
}

#[test]
fn scalar_methods_preserve_inherited_and_overridden_calls_and_error_frames() {
    compare(
        r#"<?php declare(strict_types=1);
class Meter {
    public static function scale(int $n): int { return $n * 7; }
    public function quote(int $n, int $fee): int { return $n * 3 + $fee; }
    public static function width(string $s): int { return strlen($s); }
    public function remaining(int $limit, string $s): int { return $limit - strlen($s); }
}
class Child extends Meter {
    public function quote(int $n, int $fee): int { return $fee - $n; }
}
$base = new Meter;
$child = new Child;
var_dump(Child::scale(n: 2), $base->quote(fee: 4, n: 9), $child->quote(n: 2, fee: 8));
var_dump(Child::width("é\0"), $child->remaining(s: "a\0b", limit: 9));
foreach ([PHP_INT_MAX, '4'] as $value) {
    try { $base->quote($value, 1); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine(), array_column($e->getTrace(), 'function')); }
}
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\nphpc_native_4 native\n",
            "phpc_native_2 native\nphpc_native_3 native\nphpc_native_1 fallback\n"
        ),
        "",
    );
}

#[test]
fn direct_lengths_stay_in_php_but_inlined_callers_keep_native_execution_and_replay() {
    compare(
        r#"<?php declare(strict_types=1);
function width(string $s): int { return strlen($s); }
function padded(string $s, int $pad): int { return strlen($s) + $pad; }
function available(string $s, int $offset): int { return strlen($s) - $offset; }
function viaWidth(string $s): int { return width($s) + 1; }
function total(string $s, int $pad, int $n): int {
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) { $sum += padded($s, $pad); }
    return $sum;
}
function byteAt(string $s, int $i): int { return ord($s[$i]); }
function larger(int $n): int { return ((($n * 7 + 3) & 255) + 1) * 2; }
function three(string $s): int { return ord($s[0]) + ord($s[1]) + ord($s[2]); }
var_dump(width(""), padded("é", 2), available("a\0b", 1), viaWidth("x"));
var_dump(total("é", 3, 10));
try { total("x", PHP_INT_MAX, 2); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine(), array_column($e->getTrace(), 'function')); }
var_dump(byteAt("\xff", 0), byteAt("xy", -1), larger(4), three("abc"));
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\nphpc_native_2 native\nphpc_native_3 native\n",
            "phpc_native_4 native\nphpc_native_4 fallback\nphpc_native_1 fallback\n",
            "phpc_native_5 native\nphpc_native_5 fallback\nphpc_native_6 native\nphpc_native_7 native\n"
        ),
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\nphpc_native_1 fallback\n",
            "phpc_native_2 native\nphpc_native_3 native\n"
        ),
    );
}

#[test]
fn same_class_expansions_keep_the_receiver_guard_after_pruning() {
    compare(
        r#"<?php declare(strict_types=1);
class Meter {
    public function unit(int $n): int { return $n + 1; }
    public function pair(int $n): int { return $this->unit($n) + $this->unit($n); }
}
class Child extends Meter {
    public function unit(int $n): int { echo "child\n"; return $n; }
}
$m = new Meter;
var_dump($m->unit(1), $m->pair(2), (new Child)->pair(3));
try { $m->pair(PHP_INT_MAX); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine(), array_column($e->getTrace(), 'function')); }
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\nphpc_native_1 fallback\n",
            "phpc_native_1 fallback\nphpc_native_0 fallback\n"
        ),
        "phpc_native_0 native\nphpc_native_0 fallback\nphpc_native_0 fallback\n",
    );
}

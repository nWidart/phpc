use std::fs;
use std::process::Command;

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

fn compare(source: &str, weak_caller: Option<&str>, expected_trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("entry.php"), source).unwrap();
    if let Some(caller) = weak_caller {
        fs::write(dir.path().join("weak.php"), caller).unwrap();
    }

    let php = Command::new("php")
        .current_dir(dir.path())
        .args(["-n", "entry.php"])
        .output()
        .unwrap();
    assert!(php.status.success() && php.stderr.is_empty(), "{php:?}");
    let run = phpc()
        .current_dir(dir.path())
        .env("PHPC_TRACE", "1")
        .args(["run", "entry.php"])
        .output()
        .unwrap();
    assert_eq!(run.status, php.status, "{run:?}");
    assert_eq!(
        String::from_utf8(run.stdout).unwrap(),
        String::from_utf8(php.stdout).unwrap(),
        "{source}"
    );
    assert_eq!(
        String::from_utf8(run.stderr).unwrap(),
        expected_trace,
        "{source}"
    );
}

#[test]
fn dynamic_calls_keep_php_precedence_named_arguments_and_caller_strictness() {
    compare(
        r#"<?php
declare(strict_types=1);
function mix(int $a, int $b, int $c, int $mask): int {
    $x = ($a + 2) * $b;
    $x -= $c;
    return $x - 3 * $b & $mask + 1;
}
$f = 'mix';
var_dump($f(mask: 54, c: 1, b: 5, a: 8));
try {
    $f('8', 5, 1, 54);
    throw new Exception('strict call accepted a string');
} catch (TypeError $e) {
    var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString());
}
require __DIR__ . '/weak.php';
"#,
        Some(r#"<?php var_dump($f('6', '3', '2', '15'));"#),
        "phpc_native_0 native\nphpc_native_0 native\n",
    );
}

#[test]
fn loops_dispatch_once_even_with_leaf_calls_and_cover_empty_bounds() {
    compare(
        r#"<?php
declare(strict_types=1);
function diff(int $x, int $y): int { return $y - $x; }
function fold(int $n, int $seed, int $step): int {
    $total = $seed;
    $delta = $step;
    for ($i = 0; $i < $n; ++$i) {
        $total += diff($i, $delta);
        $delta *= 2;
    }
    return $total;
}
function inclusive(int $n): int {
    $sum = 0;
    for ($i = 1; $i <= $n; $i++) {
        $sum += $i;
    }
    return $sum;
}
var_dump(fold(0, 7, 3), fold(4, 7, 3), inclusive(-1), inclusive(1), inclusive(4));
"#,
        None,
        concat!(
            "phpc_native_1 native\nphpc_native_1 native\n",
            "phpc_native_2 native\nphpc_native_2 native\nphpc_native_2 native\n",
        ),
    );
}

#[test]
fn overflow_replays_from_the_start_with_original_lines_and_stack_frames() {
    compare(
        r#"<?php
declare(strict_types=1);
function add(int $x, int $y): int { return $x + $y; }
function twiceSum(int $n, int $seed): int {
    $sum = $seed;
    for ($i = 1; $i <= $n; ++$i) {
        $sum = add($sum, $i);
    }
    return $sum * 2;
}
$r = new ReflectionFunction('twiceSum');
var_dump($r->getFileName(), $r->getStartLine(), $r->getEndLine(), __LINE__);
foreach ([PHP_INT_MAX - 1, PHP_INT_MAX - 3] as $seed) {
    try {
        twiceSum(2, $seed);
        throw new Exception('expected overflow');
    } catch (TypeError $e) {
        var_dump($e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        None,
        concat!(
            // The second addition overflows inside the leaf.
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
            // Both additions succeed, then the outer return overflows.
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 native\n",
        ),
    );
}

#[test]
fn unsupported_functions_preserve_effects_without_hiding_later_functions() {
    for candidate in [
        "function candidate(int $n): int { return observe($n, $n); }",
        "function candidate(int $n): int { echo 'side effect'; return $n + 1; }",
        "function candidate(int $n): int { $n += 2; return $n; }",
        "function candidate(int &$n): int { return $n + 1; }",
        "function candidate(int $n): int { $alias =& $n; $alias += 1; return $n; }",
        "function candidate(int $n): int { $sum += $n; return $sum; }",
        "function candidate(int $n): int { return $missing + $n; }",
        "function candidate(int $n): int {
            $sum = 0;
            for ($i = 0; $i < $n; ++$i) { $i += 1; $sum += $i; }
            return $sum;
        }",
    ] {
        compare(
            &format!(
                r#"<?php
declare(strict_types=1);
{candidate}
function later(int $x, int $y): int {{ return $x + $y; }}
function observe(int $x, int $y): int {{ echo "called"; return $x * $y; }}
set_error_handler(function ($level, $message, $file, $line) {{
    var_dump($level, $message, $file, $line);
}});
$input = 5;
var_dump(candidate($input), $input, later(2, 3));
"#
            ),
            None,
            "phpc_native_0 native\n",
        );
    }
}

#[test]
fn reusable_order_loop_inlines_a_larger_function_and_replays_its_error() {
    let dir = tempfile::tempdir().unwrap();
    let source = include_str!("../examples/loops.php");
    let script = dir.path().join("orders.php");
    fs::write(&script, source).unwrap();
    let inspect = phpc().arg("inspect").arg(&script).output().unwrap();
    assert!(inspect.status.success(), "{inspect:?}");
    let kernels: serde_json::Value = serde_json::from_slice(&inspect.stdout).unwrap();
    assert_eq!(kernels[0]["operation"], "checked_region");
    assert_eq!(kernels[1]["operation"], "checked_loop");
    assert_eq!(
        kernels[1]["operands"],
        serde_json::json!(["$lines", "$price", "$fee"])
    );
    let start = source.find("$total = 0").unwrap();
    let end = source.find("return $total;").unwrap() + "return $total;".len();
    assert_eq!(
        kernels[1]["on_overflow"]["zend_bytes"],
        serde_json::json!([start, end])
    );

    let stock = Command::new("php")
        .arg("-n")
        .arg(&script)
        .arg("50003")
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let build = dir.path().join("build");
    let result = phpc()
        .arg("build")
        .arg(&script)
        .arg(&build)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    fs::remove_file(script).unwrap();
    let moved = dir.path().join("moved");
    fs::rename(build, &moved).unwrap();
    let result = Command::new("php")
        .current_dir(dir.path())
        .env("PHPC_TRACE", "1")
        .args([
            "-n",
            "-d",
            &format!("extension={}", moved.join("native.so").display()),
            "moved/main.php",
            "50003",
        ])
        .output()
        .unwrap();
    assert_eq!(result.status, stock.status, "{result:?}");
    assert_eq!(result.stdout, stock.stdout);
    assert_eq!(result.stderr,b"phpc_native_1 native\nphpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n");
}

#[test]
fn inlining_preserves_ignored_arguments_intermediate_overflow_and_locals() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Prices;
function square(int $x, int $ignored): int { return $x * $x; }
function price(int $__phpc_result, int $fee): int {
    $base = SQUARE($__phpc_result, $fee + 1);
    return $base - 1;
}
function total(int $a, int $b): int {
    $base = price($a, $b);
    return $base - price($b, $a);
}
function neg(int $x): int { return -$x; }
function unused(int $x): int { $y = $x + 1; return $x & 255; }
var_dump(total(3, 5), unused(PHP_INT_MAX));
try { price(1, PHP_INT_MAX); } catch (\TypeError $e) { echo $e->getMessage(), $e->getLine(); }
try { neg(PHP_INT_MIN); } catch (\TypeError $e) { echo $e->getMessage(), $e->getLine(); }
"#,
        None,
        "phpc_native_2 native\nphpc_native_4 fallback\nphpc_native_1 fallback\nphpc_native_3 fallback\n",
    );
}

#[test]
fn loop_temporaries_may_be_undefined_and_globals_have_observable_writes() {
    compare(
        r#"<?php
declare(strict_types=1);
function maybe(int $n): int {
    for ($i = 0; $i < $n; ++$i) { $last = $i; }
    return $last;
}
set_error_handler(function ($level, $msg) { echo $msg; });
try { maybe(0); } catch (TypeError $e) { echo $e->getMessage(); }
var_dump(maybe(5));
"#,
        None,
        "",
    );
    compare(
        r#"<?php
declare(strict_types=1);
function mutate(int $x): int { $_GET = $x + 3; return $_GET; }
var_dump(mutate(5), $_GET);
"#,
        None,
        "",
    );
}

#[test]
fn inlining_budget_stops_exponential_growth() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("chain.php");
    let mut source =
        "<?php declare(strict_types=1); function f0(int $x): int {return $x+1;}\n".to_string();
    for i in 1..30 {
        let prev = i - 1;
        source.push_str(&format!(
            "function f{i}(int $x): int {{return f{prev}($x)+f{prev}($x);}}\n"
        ));
    }
    fs::write(&script, source).unwrap();
    let inspect = phpc().arg("inspect").arg(&script).output().unwrap();
    assert!(inspect.status.success(), "{inspect:?}");
    let kernels: Vec<serde_json::Value> = serde_json::from_slice(&inspect.stdout).unwrap();
    assert_eq!(kernels.last().unwrap()["function"], "f8"); // 511 operations
}

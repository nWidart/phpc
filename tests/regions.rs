use std::fs;
use std::process::Command;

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
    let run = Command::new(env!("CARGO_BIN_EXE_phpc"))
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
fn unsupported_functions_preserve_effects_and_stop_the_native_prefix() {
    // Each candidate must be first so a preceding rejection cannot mask it.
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
            "",
        );
    }
}

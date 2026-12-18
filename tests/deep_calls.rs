use std::fs;
use std::process::{Command, Output};
use tempfile::tempdir;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn run(cmd: &mut Command) -> Output {
    let output = cmd.output().unwrap();
    assert!(output.status.success(), "{cmd:?}: {output:?}");
    output
}

fn packed(main: &str, modules: &[(&str, &str)], trace: &str) {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    let src = dir.join("src");
    fs::create_dir(&src).unwrap();
    fs::write(src.join("main.php"), main).unwrap();
    for &(file, body) in modules {
        fs::write(src.join(file), body).unwrap();
    }
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "src/main.php"]));
    assert!(stock.stderr.is_empty(), "{stock:?}");
    run(Command::new(PHPC)
        .current_dir(dir)
        .args(["pack", "src/main.php", "bundle"])
        .args(modules.iter().map(|m| m.0)));
    fs::remove_dir_all(src).unwrap();
    let out = run(Command::new(PHPC)
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["exec", "bundle"]));
    assert_eq!(
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&stock.stdout)
    );
    assert_eq!(String::from_utf8_lossy(&out.stderr), trace);
}

const LEAF: &str = r#"<?php declare(strict_types=1);
namespace Calc;
function bump(int $n): int {
    if ($n < 0) { return 0; }
    return $n + 1;
}
"#;

const SCALE: &str = r#"<?php declare(strict_types=1);
namespace Calc;
function scale(int $n): int {
    $value = \Calc\bump($n);
    if ($value === 1) { return 7; }
    return $value * 2;
}
"#;

const ADJUST: &str = r#"<?php declare(strict_types=1);
namespace Calc;
function adjust(int $n): int {
    if ($n === 3) { return 11; }
    return \Calc\scale($n) - 1;
}
"#;

#[test]
fn repeated_three_file_calls_keep_their_own_results_and_exits() {
    packed(
        r#"<?php declare(strict_types=1);
function pair(int $n): int { return \Calc\scale($n) - \Calc\scale($n + 1); }
require __DIR__.'/leaf.php';
require __DIR__.'/scale.php';
var_dump(\pair(0));
"#,
        &[("scale.php", SCALE), ("leaf.php", LEAF)],
        "phpc_native_0 native\n",
    );
}

#[test]
fn five_file_loop_resumes_after_each_intermediate_return() {
    packed(
        r#"<?php declare(strict_types=1);
function total(int $count): int {
    $sum = 0;
    for ($i = 0; $i < $count; ++$i) {
        $sum += \Calc\price($i - 1);
    }
    return $sum + 5;
}
require __DIR__.'/price.php';
require __DIR__.'/adjust.php';
require __DIR__.'/scale.php';
require __DIR__.'/leaf.php';
var_dump(\total(6));
"#,
        &[
            ("scale.php", SCALE),
            ("leaf.php", LEAF),
            ("adjust.php", ADJUST),
            (
                "price.php",
                r#"<?php declare(strict_types=1);
namespace Calc;
function price(int $n): int { return \Calc\adjust($n) * 3; }
"#,
            ),
        ],
        "phpc_native_0 native\n",
    );
}

fn diamond(leaf: &str, modules: &[(&str, &str)]) {
    let main = r#"<?php declare(strict_types=1);
function combine(int $n): int { return \Calc\scale($n) - \Calc\offset($n); }
require __DIR__.'/scale.php';
require __DIR__.'/offset.php';
require __DIR__.'/leaf.php';
var_dump(\combine(0));
"#
    .replace("leaf.php", leaf);
    packed(&main, modules, "phpc_native_0 native\n");
}

const OFFSET: &str = r#"<?php declare(strict_types=1);
namespace Calc;
function offset(int $n): int { return \Calc\bump($n - 2) + 4; }
"#;

// Change the sorted order as well as the order passed to pack.
#[test]
fn diamond_with_shared_leaf_before_both_callers() {
    diamond(
        "a.php",
        &[
            ("a.php", LEAF),
            ("scale.php", SCALE),
            ("offset.php", OFFSET),
        ],
    );
}

#[test]
fn diamond_with_shared_leaf_after_both_callers() {
    diamond(
        "z.php",
        &[
            ("offset.php", OFFSET),
            ("scale.php", SCALE),
            ("z.php", LEAF),
        ],
    );
}

const ENTRY: &str = r#"<?php declare(strict_types=1);
function quote(int $n): int { return \Calc\adjust($n) + 10; }
require __DIR__.'/adjust.php';
require __DIR__.'/scale.php';
"#;

// Entry first, then adjust, leaf and scale in filename order.
const REPLAY_TO_SCALE: &str =
    "phpc_native_0 fallback\nphpc_native_1 fallback\nphpc_native_3 fallback\n";
const CHAIN: &[(&str, &str)] = &[
    ("scale.php", SCALE),
    ("leaf.php", LEAF),
    ("adjust.php", ADJUST),
];

#[test]
fn missing_transitive_leaf_replays_until_loaded() {
    let main = format!(
        "{ENTRY}{}",
        r#"
try {
    \quote(4);
    throw new Exception('expected an undefined function');
} catch (Error $e) {
    var_dump($e->getMessage(), basename($e->getFile()), $e->getLine(),
        array_column($e->getTrace(), 'function'));
}
require __DIR__.'/leaf.php';
var_dump(\quote(4));
"#
    );
    packed(
        &main,
        CHAIN,
        &format!("{REPLAY_TO_SCALE}phpc_native_0 native\n"),
    );
}

#[test]
fn alternate_transitive_leaf_runs_its_effect_exactly_once() {
    let main = format!(
        "{ENTRY}{}",
        r#"
require __DIR__.'/other.php';
var_dump(\quote(4));
"#
    );
    let mut modules = CHAIN.to_vec();
    modules.push((
        "other.php",
        r#"<?php declare(strict_types=1);
namespace Calc;
function bump(int $n): int {
    echo "alternate $n\n";
    return $n - 1;
}
"#,
    ));
    packed(&main, &modules, REPLAY_TO_SCALE);
}

#[test]
fn overflow_in_the_leaf_replays_the_original_php_stack() {
    let main = format!(
        "{ENTRY}{}",
        r#"
require __DIR__.'/leaf.php';
try {
    \quote(PHP_INT_MAX);
    throw new Exception('expected overflow');
} catch (TypeError $e) {
    var_dump($e->getMessage(), basename($e->getFile()), $e->getLine());
    foreach ($e->getTrace() as $frame) {
        var_dump($frame['function'], basename($frame['file']), $frame['line']);
    }
}
var_dump(\quote(2));
"#
    );
    packed(
        &main,
        CHAIN,
        &format!("{REPLAY_TO_SCALE}phpc_native_2 fallback\nphpc_native_0 native\n"),
    );
}

#[test]
fn recursive_and_effectful_chains_stay_in_zend() {
    packed(
        r#"<?php declare(strict_types=1);
function countdown(int $n): int { return \Calc\first($n) + 1; }
function loud(int $n): int { return \Calc\relay($n) + 1; }
require __DIR__.'/first.php';
require __DIR__.'/second.php';
require __DIR__.'/third.php';
var_dump(\countdown(5), \loud(6));
"#,
        &[
            (
                "first.php",
                r#"<?php declare(strict_types=1);
namespace Calc;
function first(int $n): int { return \Calc\second($n) + 1; }
function relay(int $n): int { return \Calc\forward($n) + 1; }
"#,
            ),
            (
                "second.php",
                r#"<?php declare(strict_types=1);
namespace Calc;
function second(int $n): int { return \Calc\third($n) + 1; }
function forward(int $n): int { return \Calc\report($n) + 1; }
"#,
            ),
            (
                "third.php",
                r#"<?php declare(strict_types=1);
namespace Calc;
function third(int $n): int {
    if ($n === 0) { return 4; }
    return \Calc\first($n - 1);
}
function report(int $n): int { echo "report $n\n"; return $n * 2; }
"#,
            ),
        ],
        "",
    );
}

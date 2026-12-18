use std::fs;
use std::process::{Command, Output};

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn run(cmd: &mut Command) -> Output {
    let out = cmd.output().unwrap();
    assert!(out.status.success(), "{cmd:?}: {out:?}");
    out
}

fn compare(source: &str, trace: &str) {
    let tmp = tempfile::tempdir().unwrap();
    fs::write(tmp.path().join("main.php"), source).unwrap();
    let stock = run(Command::new("php")
        .current_dir(tmp.path())
        .args(["-n", "main.php"]));
    assert!(stock.stderr.is_empty());
    let out = run(Command::new(PHPC)
        .current_dir(tmp.path())
        .env("PHPC_COST_MODEL", "1")
        .env("PHPC_TRACE", "1")
        .args(["run", "main.php"]));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(String::from_utf8_lossy(&out.stderr), trace);
}

const SOURCE: &str = r#"<?php declare(strict_types=1);
function scale(int $n): int { return $n * 7; }
function price(int $n): int { return scale($n) + 3; }
function pair(int $n): int { return price($n) + price(2); }
function total(int $n): int {
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) { $sum += price($i); }
    return $sum;
}
$f = 'scale';
var_dump($f(n: 4), price(4), pair(4), total(0), total(8));
foreach (['scale','price','pair'] as $name) {
    try { $name(PHP_INT_MAX); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine(), array_column($e->getTrace(), 'function')); }
}
"#;

#[test]
fn direct_calls_stay_in_php_while_outer_regions_inline_and_replay() {
    compare(
        SOURCE,
        "phpc_native_0 native\nphpc_native_1 native\nphpc_native_2 native\nphpc_native_2 native\nphpc_native_0 fallback\nphpc_native_1 fallback\nphpc_native_0 fallback\n",
    );
    let tmp = tempfile::tempdir().unwrap();
    fs::write(tmp.path().join("main.php"), SOURCE).unwrap();
    let mut inspect = Command::new(PHPC);
    inspect
        .current_dir(tmp.path())
        .args(["inspect", "main.php"])
        .env("PHPC_INSPECT_SKIPS", "1");
    let full = run(inspect.env_remove("PHPC_COST_MODEL"));
    let selected = run(inspect.env("PHPC_COST_MODEL", "1"));
    let json = |bytes: &[u8]| serde_json::from_slice::<Vec<serde_json::Value>>(bytes).unwrap();
    assert_eq!(json(&full.stdout).len(), 4);
    assert_eq!(json(&selected.stdout).len(), 3);
    assert_eq!(
        json(&selected.stderr),
        [serde_json::json!({"line":2,"function":"scale","reason":"inline_only"}),]
    );
}

#[test]
fn scalar_budget_keeps_division_branches_and_longer_expressions() {
    compare(
        r#"<?php declare(strict_types=1);
function tiny(int $x, int $y): int { return $x * $y + 3; }
function four(int $x): int { return (($x * 3 + 4) & 7) + 1; }
function large(int $x): int { return ((($x * 3 + 4) & 7) + 1) * 2; }
function halve(int $x): int { return intdiv($x, 2); }
function cap(int $x): int { if ($x > 5) { return 5; } return $x + 1; }
class Value { public static function change(int $x): int { return $x + 1; } }
var_dump(tiny(4,5), four(4), large(4), halve(4), cap(4), Value::change(4));
"#,
        "phpc_native_0 native\nphpc_native_1 native\nphpc_native_2 native\n",
    );
}

#[test]
fn removed_wrapper_does_not_shift_json_links() {
    let (pricing, _) = include_str!("../examples/checkout/checkout.php")
        .split_once("const MAX_RECORD_BYTES")
        .unwrap();
    let mut source = pricing.replace(
        "function lineTotal",
        "function tiny(int $x): int { return $x + 1; }\nfunction lineTotal",
    );
    source.push_str(
        r#"
echo orderResponse('{"items":[{"unit_cents":5000,"quantity":1}]}');
try { orderResponse('{'); } catch (JsonException $e) { echo $e->getMessage(); }
"#,
    );
    compare(
        &source,
        "phpc_native_3 native\nphpc_native_3 fallback\nphpc_native_2 replay\n",
    );
}

#[test]
fn linked_target_retains_its_binding_and_unreferenced_neighbor_does_not() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::write(
        dir.join("main.php"),
        r#"<?php declare(strict_types=1);
function twice(int $n): int { return \Lib\fee($n) * 2; }
try { twice(1); } catch (Error $e) { echo $e->getMessage(); }
require __DIR__.'/lib.php';
var_dump(twice(2), Lib\fee(4), Lib\other(3));
"#,
    )
    .unwrap();
    fs::write(
        dir.join("lib.php"),
        r#"<?php declare(strict_types=1);
namespace Lib;
function other(int $n): int { return $n - 1; }
function fee(int $n): int { return $n + 1; }
"#,
    )
    .unwrap();
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "main.php"]));
    assert!(stock.stderr.is_empty());
    run(Command::new(PHPC)
        .current_dir(dir)
        .env("PHPC_COST_MODEL", "1")
        .args(["pack", "main.php", "bundle", "lib.php"]));
    fs::remove_file(dir.join("lib.php")).unwrap();
    let out = run(Command::new(PHPC)
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["exec", "bundle"]));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(
        String::from_utf8_lossy(&out.stderr),
        "phpc_native_0 fallback\nphpc_native_0 native\nphpc_native_1 native\n"
    );
}

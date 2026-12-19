use serde_json::{Value, json};
use std::fs;
use std::path::Path;
use std::process::{Command, Output};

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

fn build(cmd: &mut Command) -> Vec<Value> {
    let out = run(cmd.env("PHPC_ANALYSIS", "1"));
    std::str::from_utf8(&out.stderr)
        .unwrap()
        .lines()
        .filter(|s| s.starts_with('{'))
        .map(|s| serde_json::from_str(s).unwrap())
        .collect()
}

fn compare(dir: &Path, source: &str, trace: &str) -> (Vec<Value>, String) {
    fs::write(dir.join("main.php"), source).unwrap();
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "main.php"]));
    assert!(stock.stderr.is_empty(), "{stock:?}");
    let report = build(phpc().current_dir(dir).args(["build", "main.php", "out"]));
    let out = run(Command::new("php")
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["-n", "-d", "extension=out/native.so", "out/main.php"]));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(String::from_utf8(out.stderr).unwrap(), trace);
    (
        report,
        fs::read_to_string(dir.join("out/native.c")).unwrap(),
    )
}

#[test]
fn guarded_arithmetic_keeps_unknown_and_boundary_overflows_checked() {
    let tmp = tempfile::tempdir().unwrap();
    let (report, c) = compare(
        tmp.path(),
        r#"<?php declare(strict_types=1);
function bounded(int $x, int $y): int {
    if ($x < -300) { return 0; }
    if (300 < $x) { return 0; }
    if ($y >= 0) { $rate = 3; } else { $rate = 7; }
    return $x * $rate + ($y & 255) - 7;
}
function edge(int $x): int {
    if ($x !== 9223372036854775807) { return $x + 1; }
    return 0;
}
function unknown(int $x): int {
    if ($x < 0) { $y = 0; } else { $y = $x; }
    return $y + 1;
}
function negative(int $x): int { return -$x; }
foreach ([PHP_INT_MIN, -300, -1, 0, 300, 301, PHP_INT_MAX] as $x) {
    var_dump(bounded($x, $x), edge($x));
}
try { unknown(PHP_INT_MAX); } catch (TypeError $e) { echo $e->getMessage(); }
try { negative(PHP_INT_MIN); } catch (TypeError $e) { echo $e->getMessage(); }
"#,
        &("phpc_native_0 native\nphpc_native_1 native\n".repeat(7)
            + "phpc_native_2 fallback\nphpc_native_3 fallback\n"),
    );
    assert_eq!(report.len(), 4);
    assert_eq!(report[0]["checked"], 0);
    assert!(
        report[0]["proven"]
            .as_object()
            .unwrap()
            .values()
            .any(|b| *b == json!([-2100, 2100]))
    );
    assert_eq!(report[1]["checked"], 0);
    assert_eq!(report[2]["checked"], 1);
    assert_eq!(report[3]["checked"], 1);
    assert_eq!(c.matches("__builtin_add_overflow").count(), 1);
    assert_eq!(c.matches("__builtin_sub_overflow").count(), 1);
    assert!(!c.contains("__builtin_mul_overflow"));
}

#[test]
fn induction_bounds_cover_zero_trips_and_reject_conditional_writes() {
    let tmp = tempfile::tempdir().unwrap();
    let (report, _) = compare(
        tmp.path(),
        r#"<?php declare(strict_types=1);
function sum(int $n): int {
    if ($n > 100) { return 0; }
    $s = 0;
    for ($i = 1; $i <= $n; ++$i) { $s -= $i * 3; }
    return $s + $i;
}
function grow(int $n): int {
    $s = 1;
    for ($i = 0; $i < $n; ++$i) { $s *= 2; }
    return $s;
}
function mutate(array $rows, int $seed): int {
    $total = 0;
    foreach ($rows as $item) {
        if ($item === 1) { $total = $seed; }
        $total += 2;
    }
    return $total + 1;
}
function late(int $n): int {
    $total = 9223372036854775806;
    for ($i = 0; $i < $n; ++$i) { $total += 1; }
    return $total;
}
var_dump(sum(-1),sum(0),sum(100),sum(101),grow(62),mutate([],PHP_INT_MAX),late(1));
foreach ([fn()=>grow(63),fn()=>mutate([0,1],PHP_INT_MAX),fn()=>late(2)] as $f) {
    try { $f(); } catch (TypeError $e) { echo $e->getMessage(); }
}
"#,
        &("phpc_native_0 native\n".repeat(4)
            + "phpc_native_1 native\nphpc_native_2 native\nphpc_native_3 native\nphpc_native_1 fallback\nphpc_native_2 fallback\nphpc_native_3 fallback\n"),
    );
    assert_eq!(report[0]["checked"], 0);
    assert_eq!(report[1]["checked"], 1);
    assert_eq!(report[2]["checked"], 2);
    assert_eq!(report[3]["checked"], 1);
}

#[test]
fn return_join_cannot_drop_an_extreme_value() {
    let tmp = tempfile::tempdir().unwrap();
    let (report, _) = compare(
        tmp.path(),
        r#"<?php declare(strict_types=1);
function pick(int $x): int {
    if ($x === 3) { return 9223372036854775807; }
    return $x & 7;
}
function nextValue(int $x): int { return pick($x) + 1; }
var_dump(nextValue(1));
try { nextValue(3); } catch (TypeError $e) { echo $e->getMessage(); }
"#,
        "phpc_native_1 native\nphpc_native_1 fallback\nphpc_native_0 native\n",
    );
    assert_eq!(report[1]["checked"], 1);
}

#[test]
fn validated_json_bounds_are_private_to_the_fused_consumer() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::write(
        dir.join("main.php"),
        include_str!("../examples/checkout/checkout.php"),
    )
    .unwrap();
    let report = build(phpc().current_dir(dir).args(["build", "main.php", "out"]));
    assert_eq!(report[1]["json_schema"], false);
    assert_eq!(report[1]["checked"], 6);
    assert_eq!(report[2]["json_schema"], true);
    assert_eq!(report[2]["checked"], 0);
    assert_eq!(report[2]["proven"].as_object().unwrap().len(), 7);
    let c = fs::read_to_string(dir.join("out/native.c")).unwrap();
    let compute = c
        .split_once("static bool phpc_compute_2(")
        .unwrap()
        .1
        .split_once("fallback:")
        .unwrap()
        .0;
    assert!(!compute.contains("_overflow("));
    assert_eq!(compute.matches("phpc_divide(").count(), 2);
    let item = json!({"unit_cents":1000000,"quantity":1000});
    let order = json!({"items":vec![item;1000],"discount_percent":50});
    fs::write(dir.join("order"), order.to_string()).unwrap();
    let input = || fs::File::open(dir.join("order")).unwrap();
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "main.php"])
        .stdin(input()));
    let compiled = run(Command::new("php")
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["-n", "-d", "extension=out/native.so", "out/main.php"])
        .stdin(input()));
    assert_eq!(compiled.stdout, stock.stdout);
    assert_eq!(compiled.stderr, b"phpc_native_3 native\n");
}

fn copy_parcels(src: &Path) {
    for file in ["main.php", "price.php", "blocks.php", "round.php"] {
        fs::copy(
            Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("examples/parcels")
                .join(file),
            src.join(file),
        )
        .unwrap();
    }
}

#[test]
fn parcel_guards_reach_the_outer_loop_even_after_type_tests_fold() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let src = dir.join("src");
    fs::create_dir_all(src.join("vendor/composer")).unwrap();
    copy_parcels(&src);
    fs::write(
        src.join("composer.json"),
        r#"{"autoload":{"files":["price.php","blocks.php","round.php"]}}"#,
    )
    .unwrap();
    for stub in [
        "autoload.php",
        "composer/autoload_real.php",
        "composer/autoload_static.php",
        "composer/ClassLoader.php",
    ] {
        fs::write(src.join("vendor").join(stub), "<?php").unwrap();
    }
    let report =
        build(
            phpc()
                .current_dir(dir)
                .args(["build", "--composer", "src/main.php", "out"]),
        );
    let outer = report
        .iter()
        .find(|r| r["effects"]["iterates"] == true)
        .unwrap();
    assert_eq!(outer["function"], "shippingTotal");
    assert_eq!(outer["checked"], 0);
    assert_eq!(
        outer["effects"],
        json!({
            "bindings":[r"parcel\blocks",r"parcel\price",r"parcel\roundup"],
            "inlined_functions":3,
            "linked_depth":3,"reads_rows":true,"iterates":true,"requires_is_int":true,"uses_intdiv":true
        })
    );
    assert!(
        report
            .iter()
            .filter(|r| r["effects"]["iterates"] == false)
            .all(|r| r["checked"].as_u64().unwrap() > 0)
    );
    fs::write(
        dir.join("run.php"),
        r#"<?php
if (!function_exists('is_int')) {
    function is_int($value) { echo "tested ", $value, "\n"; return false; }
}
if (!function_exists('intdiv')) {
    function intdiv($value, $by) { echo "tested ", $value, "/", $by, "\n"; return 17; }
}
require $argv[1];
"#,
    )
    .unwrap();
    for disabled in ["", "is_int", "intdiv"] {
        let invoke = |compiled: bool| {
            let mut php = Command::new("php");
            php.current_dir(dir).arg("-n");
            php.arg("-d").arg(format!("disable_functions={disabled}"));
            if compiled {
                php.args(["-d", "extension=out/native.so"])
                    .env("PHPC_TRACE", "1");
            }
            run(php.arg("run.php").arg(if compiled {
                "out/app/main.php"
            } else {
                "src/main.php"
            }))
        };
        let stock = invoke(false);
        let out = invoke(true);
        assert!(stock.stderr.is_empty());
        assert_eq!(out.stdout, stock.stdout);
        let trace = String::from_utf8(out.stderr).unwrap();
        if !disabled.is_empty() {
            assert_eq!(
                String::from_utf8(out.stdout)
                    .unwrap()
                    .matches("tested ")
                    .count(),
                5
            );
            assert_eq!(trace.lines().count(), 18, "{trace}");
            // is_int is checked on entry. intdiv is guarded at the call,
            // so the empty batch and each roundUp still run natively.
            let expected = if disabled == "is_int" { 18 } else { 12 };
            assert_eq!(trace.matches(" fallback\n").count(), expected, "{trace}");
        } else {
            assert_eq!(
                trace,
                format!("phpc_native_{} native\n", outer["kernel"]).repeat(3)
            );
        }
    }
}

#[test]
fn linked_depth_limit_leaves_the_outer_call_in_zend() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let mut entry = String::from(
        "<?php declare(strict_types=1);\nfunction outer(int $x):int{return \\f1($x)+1;}\n",
    );
    let mut files = Vec::new();
    for n in 1..=9 {
        let file = format!("m{n}.php");
        let value = if n == 9 {
            "$x".to_string()
        } else {
            format!("\\f{}($x)", n + 1)
        };
        fs::write(
            dir.join(&file),
            format!(
                "<?php declare(strict_types=1); function f{n}(int $x):int{{return {value}+1;}}"
            ),
        )
        .unwrap();
        entry.push_str(&format!("require __DIR__.'/{file}';\n"));
        files.push(file);
    }
    entry.push_str("var_dump(outer(9));");
    fs::write(dir.join("entry.php"), entry).unwrap();
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "entry.php"]));
    let report = build(
        phpc()
            .current_dir(dir)
            .args(["pack", "entry.php", "bundle"])
            .args(files),
    );
    assert_eq!(report.len(), 9);
    assert_eq!(report[0]["effects"]["linked_depth"], 8);
    let out = run(phpc()
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["exec", "bundle"]));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(out.stderr, b"phpc_native_0 native\n");
}

#[test]
fn embedded_parcels_loads_the_chain_without_the_source_tree() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping embedded parcels without PHPC_EMBED_RUNTIME");
        return;
    }
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let src = dir.join("src");
    fs::create_dir(&src).unwrap();
    copy_parcels(&src);
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "src/main.php"]));
    run(phpc().current_dir(dir).args([
        "standalone",
        "--embedded",
        "--auto-extensions",
        "src/main.php",
        "app",
        "price.php",
        "blocks.php",
        "round.php",
    ]));
    fs::remove_dir_all(&src).unwrap();
    fs::create_dir(dir.join("moved")).unwrap();
    fs::rename(dir.join("app"), dir.join("moved/app")).unwrap();
    let out = run(Command::new(dir.join("moved/app"))
        .current_dir(dir.join("moved"))
        .env_clear()
        .env("PATH", "")
        .env("PHPC_VM_TRACE", "1")
        .env("PHPC_TRACE", "1"));
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(
        String::from_utf8(out.stderr).unwrap(),
        concat!(
            "phpc_vm main.php\nphpc_vm price.php\nphpc_vm blocks.php\nphpc_vm round.php\n",
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 native\n"
        )
    );
}

#[test]
fn keyed_values_start_unbounded_even_with_a_small_default() {
    let tmp = tempfile::tempdir().unwrap();
    let (report, _) = compare(
        tmp.path(),
        r#"<?php declare(strict_types=1);
function addMasked(array $a, int $i): int {
    $value = $a[$i + 1] ?? 0;
    return $value + (($a['mask'] & 255) * 2);
}
var_dump(addMasked(['mask' => -1], 0), addMasked([1 => 42, 'mask' => 3], 0));
try { addMasked([1 => PHP_INT_MAX, 'mask' => 1], 0); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
    assert_eq!(report[0]["effects"]["reads_keys"], true);
    assert_eq!(report[0]["effects"]["reads_rows"], false);
    assert_eq!(report[0]["checked"], 2);
    assert!(
        report[0]["proven"]
            .as_object()
            .unwrap()
            .values()
            .any(|b| *b == json!([0, 510]))
    );
}

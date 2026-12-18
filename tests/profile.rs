use serde_json::{Value, json};
use std::fs;
use std::path::Path;
use std::process::{Command, Output};

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn compiler(dir: &Path) -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.current_dir(dir)
        .env_remove("PHPC_NATIVE_VENDOR")
        .env_remove("PHPC_INSPECT_SKIPS")
        .env_remove("PHPC_COST_MODEL");
    cmd
}

fn ok(cmd: &mut Command) -> Output {
    let result = cmd.output().unwrap();
    assert!(result.status.success(), "{cmd:?}: {result:?}");
    result
}

fn compare(dir: &Path, args: &[&str], result: &Output, trace: &str) {
    let stock = Command::new("php")
        .current_dir(dir)
        .args(["-n", "-f", "main.php", "--"])
        .args(args)
        .output()
        .unwrap();
    assert_eq!(result.status, stock.status, "{result:?}");
    assert_eq!(result.stdout, stock.stdout, "{result:?}");
    assert_eq!(
        result.stderr,
        [stock.stderr.as_slice(), trace.as_bytes()].concat()
    );
}

fn build(dir: &Path) -> Vec<Value> {
    let result = ok(compiler(dir).args(["build", "--profile", "counts", "main.php", "out"]));
    decisions(&result)
}

fn decisions(result: &Output) -> Vec<Value> {
    std::str::from_utf8(&result.stderr)
        .unwrap()
        .lines()
        .map(|s| serde_json::from_str(s).unwrap())
        .collect()
}

fn run(dir: &Path, args: &[&str], trace: &str) {
    let result = ok(Command::new("php")
        .current_dir(dir)
        .args(["-n", "-d"])
        .arg(format!("extension={}", dir.join("out/native.so").display()))
        .args(["-f", "out/main.php", "--"])
        .args(args)
        .env("PHPC_TRACE", "1"));
    compare(dir, args, &result, trace);
}

#[test]
fn dynamic_calls_change_real_wrappers_and_preserve_replay() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::write(dir.join("main.php"), r#"<?php declare(strict_types=1);
function cold(int $n): int { return $n - 1; }
function hot(int $n): int { return $n + 1; }
class Base { public static function scale(int $n): int { return $n * 2; } }
class Child extends Base {}
$f = $argv[1];
$method = Child::scale(...);
var_dump($method(3), Base::scale(4), $f(n: 2), $f(5), $argv[2]);
if ($argc > 3) {
    try { hot(PHP_INT_MAX); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine(), array_column($e->getTrace(), 'function')); }
}
"#).unwrap();
    let args = ["HoT", "private argument"];
    for path in ["counts", "again"] {
        let captured = ok(compiler(dir)
            .args(["profile", "main.php", path, "--"])
            .args(args));
        compare(dir, &args, &captured, "");
    }
    let bytes = fs::read_to_string(dir.join("counts")).unwrap();
    assert!(!bytes.contains(args[1]));
    assert_eq!(bytes, fs::read_to_string(dir.join("again")).unwrap());
    assert_eq!(
        serde_json::from_str::<Value>(&bytes).unwrap()["files"][0]["entries"],
        json!([
            {"function":"cold","line":2,"calls":0},
            {"function":"hot","line":3,"calls":2},
            {"function":"Base::scale","line":4,"calls":2}
        ])
    );
    let decisions = build(dir);
    assert_eq!(
        decisions[0],
        json!({"module":"main.php","function":"cold","line":2,
        "calls":0,"emit":false,"reason":"unobserved"})
    );
    assert_eq!(decisions[1]["reason"], "observed");
    ok(compiler(dir).args(["build", "main.php", "default"]));
    let wrappers = |path| {
        fs::read_to_string(dir.join(path))
            .unwrap()
            .matches("phpc_native_")
            .count()
    };
    assert_eq!(wrappers("default/main.php"), 3);
    assert_eq!(wrappers("out/main.php"), 2);
    run(
        dir,
        &args,
        "phpc_native_1 native\nphpc_native_1 native\nphpc_native_0 native\nphpc_native_0 native\n",
    );
    run(
        dir,
        &["cold", "unused", "overflow"],
        "phpc_native_1 native\nphpc_native_1 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn zero_count_build_is_zend_only_and_rejects_mismatches_before_emission() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let source = "<?php declare(strict_types=1); function inc(int $n): int { return $n + 1; } if ($argc > 1) echo inc(3);";
    fs::write(dir.join("main.php"), source).unwrap();
    ok(compiler(dir).args(["profile", "main.php", "counts"]));
    assert_eq!(build(dir)[0]["emit"], false);
    assert!(!dir.join("out/native.so").exists());
    assert_eq!(
        fs::read_to_string(dir.join("out/main.php")).unwrap(),
        source
    );
    compare(
        dir,
        &["later"],
        &ok(Command::new("php")
            .current_dir(dir)
            .args(["-n", "out/main.php", "later"])),
        "",
    );

    let original: Value = serde_json::from_slice(&fs::read(dir.join("counts")).unwrap()).unwrap();
    let reject = |cmd: &mut Command| {
        let result = cmd
            .args(["build", "--profile", "bad", "main.php", "invalid"])
            .output()
            .unwrap();
        assert!(!result.status.success(), "{result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("profile"),
            "{result:?}"
        );
        assert!(!dir.join("invalid").exists());
    };
    for (pointer, replacement) in [
        ("/format", json!(2)),
        ("/php", json!("other")),
        ("/embedded", json!(true)),
        ("/compiler_sha256", json!("other")),
        ("/files/0/path_sha256", json!("other")),
        ("/files/0/entries/0/function", json!("different")),
        ("/files/0/entries/0/calls", json!(-1)),
        ("/files/0/entries/0/calls", json!(4294967296u64)),
        ("/files/0/entries", json!([])),
    ] {
        let mut data = original.clone();
        *data.pointer_mut(pointer).unwrap() = replacement;
        fs::write(dir.join("bad"), data.to_string()).unwrap();
        reject(&mut compiler(dir));
    }
    let mut extra = original.clone();
    extra["files"][0]["entries"][0]["args"] = json!([]);
    for data in [extra.to_string(), "{".into(), " ".repeat(1024 * 1024 + 1)] {
        fs::write(dir.join("bad"), data).unwrap();
        reject(&mut compiler(dir));
    }
    fs::copy(dir.join("counts"), dir.join("bad")).unwrap();
    reject(compiler(dir).env("PHPC_COST_MODEL", "1"));
    fs::write(dir.join("main.php"), format!("{source}\n")).unwrap();
    reject(&mut compiler(dir));
}

#[test]
fn failed_workloads_preserve_php_diagnostics_and_publish_nothing() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    for source in [
        "<?php echo 'out'; fwrite(STDERR, 'err'); exit(23);",
        "<?php function bad(",
        "<?php declare(strict_types=1); function inc(int $n): int { return $n + 1; } echo inc(PHP_INT_MAX);",
    ] {
        fs::write(dir.join("main.php"), source).unwrap();
        let result = compiler(dir)
            .args(["profile", "main.php", "counts"])
            .output()
            .unwrap();
        compare(dir, &[], &result, "");
        assert!(!dir.join("counts").exists());
    }
}

#[test]
fn json_replay_keeps_the_unreached_consumer_after_compaction() {
    let (pricing, _) = include_str!("../examples/checkout/checkout.php")
        .split_once("const MAX_RECORD_BYTES")
        .unwrap();
    let source = format!(
        "{pricing}\n{}",
        r#"
if (($argv[1] ?? '') === 'skip') return;
try { echo orderResponse($argv[1] ?? '{'); }
catch (JsonException $e) { echo $e->getMessage(); }
"#
    );
    for training in ["{", "skip"] {
        let tmp = tempfile::tempdir().unwrap();
        let base = tmp.path();
        fs::write(base.join("main.php"), &source).unwrap();
        ok(compiler(base).args(["profile", "main.php", "counts", "--", training]));
        let report = build(base);
        assert_eq!(report[0]["emit"], false);
        assert_eq!(report[1]["calls"], 0);
        assert_eq!(report[1]["reason"], "json_dependency");
        if training == "skip" {
            assert_eq!(report[2]["reason"], "json_dependency");
            assert_eq!(report[3]["reason"], "unobserved_loop");
        }
        run(base, &[], "phpc_native_2 fallback\nphpc_native_1 replay\n");
        run(
            base,
            &[r#"{"items":[{"unit_cents":5000,"quantity":1}]}"#],
            "phpc_native_2 native\n",
        );
    }
}

#[test]
fn explicit_embedded_modules_keep_unloaded_binding_guards() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping embedded profile test: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::write(
        dir.join("main.php"),
        r#"<?php declare(strict_types=1);
function twice(int $n): int { return \Lib\fee($n) * 2; }
try { twice(1); } catch (Error $e) { echo $e->getMessage(), "\n"; }
if ($argc > 1) {
    require __DIR__.'/lib.php';
    var_dump(twice(2), Lib\other(3));
}
"#,
    )
    .unwrap();
    let lib = r#"<?php declare(strict_types=1);
namespace Lib;
function other(int $n): int {return $n - 1;}
function fee(int $n): int {return $n + 1;}
"#;
    fs::write(dir.join("lib.php"), lib).unwrap();
    let capture =
        ok(compiler(dir).args(["profile", "--embedded", "main.php", "counts", "lib.php"]));
    compare(dir, &[], &capture, "");
    let args = [
        "standalone",
        "--embedded",
        "--profile",
        "counts",
        "main.php",
        "app",
        "lib.php",
    ];
    fs::write(dir.join("lib.php"), format!("{lib}\n")).unwrap();
    assert!(!compiler(dir).args(args).output().unwrap().status.success());
    assert!(!dir.join("app").exists());
    fs::write(dir.join("lib.php"), lib).unwrap();
    let result = ok(compiler(dir).args(args));
    let last: Value = serde_json::from_str(
        String::from_utf8_lossy(&result.stderr)
            .lines()
            .last()
            .unwrap(),
    )
    .unwrap();
    assert_eq!(
        last,
        json!({"function":"Lib\\fee","module":"lib.php","line":4,"calls":0,"emit":true,"reason":"binding"})
    );
    let stock = ok(Command::new("php")
        .current_dir(dir)
        .args(["-n", "main.php", "later"]));
    fs::remove_file(dir.join("main.php")).unwrap();
    fs::remove_file(dir.join("lib.php")).unwrap();
    let linked = ok(Command::new(dir.join("app"))
        .current_dir(dir)
        .arg("later")
        .env("PHPC_TRACE", "1"));
    assert_eq!(linked.stdout, stock.stdout);
    assert_eq!(
        linked.stderr,
        b"phpc_native_0 fallback\nphpc_native_0 native\n"
    );
}

#[test]
fn profiling_does_not_override_inline_only_or_change_the_source() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let entry = dir.join("main.php");
    let source = r#"<?php declare(strict_types=1);
function scale(int $n): int { return $n * 7; }
function price(int $n): int { return scale($n) + 3; }
var_dump(price(4));
"#;
    fs::write(&entry, source).unwrap();
    ok(compiler(dir)
        .env("PHPC_COST_MODEL", "1")
        .args(["profile", "main.php", "counts"]));
    let out = ok(compiler(dir).env("PHPC_COST_MODEL", "1").args([
        "build",
        "--profile",
        "counts",
        "main.php",
        "out",
    ]));
    let first: Value =
        serde_json::from_str(String::from_utf8_lossy(&out.stderr).lines().next().unwrap()).unwrap();
    assert_eq!(first["calls"], 1);
    assert_eq!(first["reason"], "inline_only");
    assert_eq!(first["emit"], false);
    assert_eq!(fs::read_to_string(&entry).unwrap(), source);
    run(dir, &[], "phpc_native_0 native\n");
    fs::write(&entry, "<?php file_put_contents(__FILE__, 'changed');").unwrap();
    assert!(
        !compiler(dir)
            .args(["profile", "main.php", "counts"])
            .output()
            .unwrap()
            .status
            .success()
    );
    assert_ne!(fs::read_to_string(&entry).unwrap(), "changed");
    let changed = compiler(dir)
        .args(["profile", "main.php", "changed"])
        .output()
        .unwrap();
    assert!(!changed.status.success());
    assert!(String::from_utf8_lossy(&changed.stderr).contains("source changed"));
    assert!(!dir.join("changed").exists());
}

fn composer_app(dir: &Path) {
    fs::create_dir(dir.join("src")).unwrap();
    fs::create_dir(dir.join("package")).unwrap();
    fs::write(
        dir.join("package/composer.json"),
        r#"{
        "name":"demo/vendor", "version":"1.0.0", "autoload":{"files":["boot.php"]}
    }"#,
    )
    .unwrap();
    fs::write(
        dir.join("package/boot.php"),
        "<?php declare(strict_types=1); function vendorAdd(int $n): int { return $n + 2; }",
    )
    .unwrap();
    fs::write(
        dir.join("composer.json"),
        r#"{
        "repositories": [
            {"packagist.org": false},
            {"type":"path", "url":"package", "options":{"symlink":false}}
        ],
        "require":{"demo/vendor":"1.0.0"},
        "autoload": {"psr-4": {"Demo\\": "src/"}, "files": ["src/Caller.php"]}
    }"#,
    )
    .unwrap();
    fs::write(dir.join("src/Caller.php"), "<?php").unwrap();
    ok(Command::new("composer")
        .current_dir(dir)
        .env("COMPOSER_HOME", dir.join("home"))
        .env("COMPOSER_DISABLE_NETWORK", "1")
        .env_remove("COMPOSER")
        .env_remove("COMPOSER_VENDOR_DIR")
        .args([
            "install",
            "--no-dev",
            "--no-interaction",
            "--no-plugins",
            "--no-scripts",
        ]));
}

const PROJECT_BUILD: [&str; 6] = [
    "build",
    "--composer",
    "--profile",
    "counts",
    "main.php",
    "out",
];

fn run_composer(dir: &Path, args: &[&str], trace: &str) {
    let result = ok(Command::new("php")
        .current_dir(dir)
        .args([
            "-n",
            "-d",
            "extension=out/native.so",
            "-f",
            "out/app/main.php",
            "--",
        ])
        .args(args)
        .env("PHPC_TRACE", "1"));
    compare(dir, args, &result, trace);
}

#[test]
fn incomplete_composer_training_keeps_both_rates_and_replays_unseen_inputs() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    composer_app(dir);
    fs::write(
        dir.join("src/Caller.php"),
        include_str!("../benchmarks/composer-profile/rates.php"),
    )
    .unwrap();
    fs::write(
        dir.join("main.php"),
        r#"<?php
require __DIR__.'/vendor/autoload.php';
$weights = json_decode($argv[1], true);
try {
    if ($argc == 2) var_dump(Shipping\domestic($weights));
    else var_dump(Shipping\express($weights));
} catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
"#,
    )
    .unwrap();
    let training = ok(compiler(dir).args([
        "profile",
        "--composer",
        "main.php",
        "counts",
        "--",
        "[2,5,7]",
    ]));
    compare(dir, &["[2,5,7]"], &training, "");
    let build = ok(compiler(dir).args(PROJECT_BUILD));
    let decisions = decisions(&build);
    assert_eq!(decisions.len(), 2);
    assert_eq!(decisions[0]["reason"], "observed");
    assert_eq!(
        decisions[1],
        json!({"module":"src/Caller.php", "function":"Shipping\\express", "line":15,
        "calls":0, "emit":true, "reason":"unobserved_loop"})
    );
    for (input, trace) in [
        ("[1,2,3]", "phpc_native_1 native\n"),
        ("[]", "phpc_native_1 native\n"),
        (r#"[1,"2"]"#, "phpc_native_1 fallback\n"),
        ("[1,9223372036854775807]", "phpc_native_1 fallback\n"),
    ] {
        let args = [input, "express"];
        run_composer(dir, &args, trace);
    }
}

#[test]
fn empty_training_keeps_counted_loops_after_scalar_pruning() {
    let source = r#"<?php declare(strict_types=1);
function tiny(int $n): int { return $n + 1; }
function total(int $n, int $base): int {
    $sum = $base;
    for ($i = 0; $i < $n; ++$i) { $sum += $i; }
    return $sum;
}
if ($argc > 1) {
    var_dump(tiny(4), total(0, 7), total(100, 1));
    try { total(2, PHP_INT_MAX); }
    catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
}
"#;
    for cost in ["0", "1"] {
        let tmp = tempfile::tempdir().unwrap();
        let base = tmp.path();
        fs::write(base.join("main.php"), source).unwrap();
        ok(compiler(base)
            .env("PHPC_COST_MODEL", cost)
            .args(["profile", "main.php", "counts"]));
        let out = ok(compiler(base).env("PHPC_COST_MODEL", cost).args([
            "build",
            "--profile",
            "counts",
            "main.php",
            "out",
        ]));
        let decisions = decisions(&out);
        assert_eq!(decisions.len(), 2);
        assert_eq!(decisions[0]["emit"], false);
        assert_eq!(
            decisions[0]["reason"],
            if cost == "1" {
                "inline_only"
            } else {
                "unobserved"
            }
        );
        assert_eq!(decisions[1]["reason"], "unobserved_loop");
        run(
            base,
            &["later"],
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
        );
    }
}

#[test]
fn composer_autoload_selects_wrappers_and_preserves_cold_calls_and_guards() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    composer_app(dir);
    fs::write(
        dir.join("main.php"),
        r#"<?php
require __DIR__.'/vendor/autoload.php';
var_dump(vendorAdd(5));
$method = $argv[1];
try { var_dump(Demo\Prices::$method((int)$argv[2])); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
if ($argc > 3) require __DIR__.'/src/Fees.php';
try { var_dump(twice(3)); } catch (Error $e) { echo $e->getMessage(); }
"#,
    )
    .unwrap();
    fs::write(
        dir.join("src/Caller.php"),
        r#"<?php declare(strict_types=1);
function twice(int $n): int { return \Lib\fee($n) * 2; }
"#,
    )
    .unwrap();
    fs::write(
        dir.join("src/Fees.php"),
        r#"<?php declare(strict_types=1);
namespace Lib;
function fee(int $n): int { return $n + 1; }
"#,
    )
    .unwrap();
    fs::write(
        dir.join("src/Prices.php"),
        r#"<?php declare(strict_types=1);
namespace Demo;
final class Prices {
    public static function cold(int $n): int { return $n - 1; }
    public static function hot(int $n): int { return $n + 1; }
}
"#,
    )
    .unwrap();
    let args = ["hot", "2"];
    let captured = ok(compiler(dir)
        .args(["profile", "--composer", "main.php", "counts", "--"])
        .args(args));
    compare(dir, &args, &captured, "");
    ok(compiler(dir).args(["build", "--composer", "main.php", "default"]));
    let build = ok(compiler(dir).args(PROJECT_BUILD));
    let decisions = decisions(&build);
    assert_eq!(
        Value::Array(decisions),
        json!([
            {"module":"src/Caller.php","function":"twice","line":2,"calls":1,"emit":true,"reason":"observed"},
            {"module":"src/Fees.php","function":"Lib\\fee","line":3,"calls":0,"emit":true,"reason":"binding"},
            {"module":"src/Prices.php","function":"Demo\\Prices::cold","line":4,"calls":0,"emit":false,"reason":"unobserved"},
            {"module":"src/Prices.php","function":"Demo\\Prices::hot","line":5,"calls":1,"emit":true,"reason":"observed"}
        ])
    );
    for (tree, count) in [("default", 2), ("out", 1)] {
        let source = fs::read_to_string(dir.join(tree).join("app/src/Prices.php")).unwrap();
        assert_eq!(source.matches("phpc_native_").count(), count);
        let vendor = "vendor/demo/vendor/boot.php";
        assert_eq!(
            fs::read(dir.join(tree).join("app").join(vendor)).unwrap(),
            fs::read(dir.join(vendor)).unwrap()
        );
    }
    run_composer(
        dir,
        &["hot", "41", "load"],
        "phpc_native_2 native\nphpc_native_0 native\n",
    );
    run_composer(dir, &["cold", "9"], "phpc_native_0 fallback\n");
    run_composer(
        dir,
        &["hot", "9223372036854775807"],
        "phpc_native_2 fallback\nphpc_native_0 fallback\n",
    );
}

#[test]
fn composer_validates_the_whole_inventory_before_publication() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    composer_app(dir);
    fs::write(
        dir.join("main.php"),
        "<?php require __DIR__.'/vendor/autoload.php';",
    )
    .unwrap();
    fs::write(
        dir.join("src/Caller.php"),
        "<?php declare(strict_types=1); function inc(int $n): int { return $n + 1; }",
    )
    .unwrap();
    ok(compiler(dir).args(["profile", "--composer", "main.php", "counts"]));
    let reject = || {
        let result = compiler(dir).args(PROJECT_BUILD).output().unwrap();
        assert!(!result.status.success(), "{result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("profile"),
            "{result:?}"
        );
        assert!(!dir.join("out").exists());
    };
    for file in [
        "composer.json",
        "composer.lock",
        "vendor/composer/installed.json",
        "vendor/composer/autoload_psr4.php",
        "main.php",
        "src/Caller.php",
    ] {
        let path = dir.join(file);
        let original = fs::read_to_string(&path).unwrap();
        fs::write(&path, format!("{original}\n")).unwrap();
        reject();
        fs::write(path, original).unwrap();
    }
    fs::write(dir.join("src/Added.php"), "<?php").unwrap();
    reject();
    fs::remove_file(dir.join("src/Added.php")).unwrap();
    let mut profile: Value =
        serde_json::from_slice(&fs::read(dir.join("counts")).unwrap()).unwrap();
    assert_eq!(profile["files"][0]["entries"][0]["function"], "inc");
    profile["files"][0]["entries"] = json!([]);
    fs::write(dir.join("counts"), profile.to_string()).unwrap();
    reject();
    fs::remove_file(dir.join("counts")).unwrap();
    ok(compiler(dir).args(["profile", "main.php", "counts"]));
    reject();

    fs::write(
        dir.join("main.php"),
        "<?php file_put_contents(__DIR__.'/composer.json', ' ', FILE_APPEND);",
    )
    .unwrap();
    let changed = compiler(dir)
        .args(["profile", "--composer", "main.php", "changed"])
        .output()
        .unwrap();
    assert!(!changed.status.success());
    assert!(!dir.join("changed").exists());
}

#[test]
fn composer_without_strict_units_keeps_the_original_tree_and_entry_identity() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    composer_app(dir);
    // A package can change policy without contributing any candidate units.
    fs::write(dir.join("vendor/demo/vendor/boot.php"), "<?php").unwrap();
    let source = "<?php require dirname(__DIR__).'/vendor/autoload.php'; echo $argv[1];";
    for file in ["src/one.php", "src/two.php"] {
        fs::write(dir.join(file), source).unwrap();
    }
    ok(compiler(dir).args([
        "profile",
        "--composer",
        "src/one.php",
        "counts",
        "--",
        "train",
    ]));
    let mut args = PROJECT_BUILD;
    args[4] = "src/two.php";
    assert!(!compiler(dir).args(args).output().unwrap().status.success());
    assert!(!dir.join("out").exists());
    args[4] = "src/one.php";
    let changed = compiler(dir)
        .env("PHPC_NATIVE_VENDOR", "demo/vendor")
        .args(args)
        .output()
        .unwrap();
    assert!(!changed.status.success(), "{changed:?}");
    assert!(String::from_utf8_lossy(&changed.stderr).contains("profile does not match"));
    assert!(!dir.join("out").exists());
    let built = ok(compiler(dir).args(args));
    assert!(String::from_utf8_lossy(&built.stdout).contains("0 native functions"));
    let result = ok(Command::new("php")
        .current_dir(dir)
        .args([
            "-n",
            "-d",
            "extension=out/native.so",
            "out/app/src/one.php",
            "held-out",
        ])
        .env("PHPC_TRACE", "1"));
    assert_eq!(result.stdout, b"held-out");
    assert!(result.stderr.is_empty());
}

#[test]
fn frequently_called_scalar_methods_stay_in_php_under_cost_selection() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    fs::write(
        dir.join("main.php"),
        r#"<?php declare(strict_types=1);
class Meter {
    public function left(string $s, int $n): int { return $n - strlen($s); }
    public static function price(int $n): int { return $n * 7 + 3; }
    public function sum(int $n): int {
        $s = 0;
        for ($i = 0; $i < $n; ++$i) { $s += $i; }
        return $s;
    }
}
$m = new Meter;
$total = 0;
for ($i = 0; $i < 1000; ++$i) { $total += $m->left("abc", Meter::price($i)); }
var_dump($total);
if ($argc > 1) var_dump($m->sum(64));
"#,
    )
    .unwrap();
    let cmd = || {
        let mut c = compiler(dir);
        c.env("PHPC_COST_MODEL", "1");
        c
    };
    let training = ok(cmd().args(["profile", "main.php", "counts"]));
    compare(dir, &[], &training, "");
    let plan = decisions(&ok(cmd().args([
        "build",
        "--profile",
        "counts",
        "main.php",
        "out",
    ])));
    assert_eq!(plan.len(), 3);
    for entry in &plan[..2] {
        assert_eq!(entry["calls"], 1000);
        assert_eq!(entry["reason"], "inline_only");
        assert_eq!(entry["emit"], false);
    }
    assert_eq!(plan[2]["reason"], "unobserved_loop");
    run(dir, &["later"], "phpc_native_0 native\n");
}

#[test]
fn vendor_profiles_bind_package_selection_and_preserve_live_guards() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    composer_app(dir);
    fs::write(
        dir.join("src/Caller.php"),
        r#"<?php declare(strict_types=1);
function bill(int $n): int { return \vendorAdd($n) * 2; }
"#,
    )
    .unwrap();
    fs::write(
        dir.join("vendor/demo/vendor/boot.php"),
        r#"<?php declare(strict_types=1);
function vendorAdd(int $n): int { return $n + 2; }
function increment(int $n): int { return $n + 1; }
function vendorSum(array $values): int {
    $sum = 0;
    foreach ($values as $v) { $sum += $v; }
    return $sum;
}
"#,
    )
    .unwrap();
    fs::write(
        dir.join("main.php"),
        r#"<?php
if ($argc > 1) {
    require __DIR__.'/src/Caller.php';
    try { bill(2); } catch (Error $e) { echo $e->getMessage(), "\n"; }
    require __DIR__.'/vendor/demo/vendor/boot.php';
    var_dump(vendorSum([1, 2]));
} else {
    require __DIR__.'/vendor/autoload.php';
}
var_dump(bill(4), increment(6));
"#,
    )
    .unwrap();
    let selected = || {
        let mut cmd = compiler(dir);
        cmd.env("PHPC_NATIVE_VENDOR", "demo/vendor");
        cmd
    };
    let training = ok(selected().args(["profile", "--composer", "main.php", "counts"]));
    compare(dir, &[], &training, "");
    let mismatch = compiler(dir)
        .env_remove("PHPC_NATIVE_VENDOR")
        .args(PROJECT_BUILD)
        .output()
        .unwrap();
    assert!(!mismatch.status.success());
    assert!(String::from_utf8_lossy(&mismatch.stderr).contains("profile does not match"));
    assert!(!dir.join("out").exists());
    let plan = decisions(&ok(selected().args(PROJECT_BUILD)));
    assert_eq!(plan.len(), 4);
    for (row, (name, calls, reason)) in plan.iter().zip([
        ("bill", 1, "observed"),
        ("vendorAdd", 1, "binding"),
        ("increment", 1, "inline_only"),
        ("vendorSum", 0, "unobserved_loop"),
    ]) {
        assert_eq!(row["function"], name);
        assert_eq!(row["calls"], calls);
        assert_eq!(row["reason"], reason);
    }
    run_composer(dir, &[], "phpc_native_0 native\n");
    run_composer(
        dir,
        &["late"],
        "phpc_native_0 fallback\nphpc_native_2 native\nphpc_native_0 native\n",
    );
}

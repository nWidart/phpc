use serde_json::{Value, json};
use std::fs;
use std::path::Path;
use std::process::{Command, Output};

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn compiler(dir: &Path) -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.current_dir(dir)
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
    String::from_utf8(result.stderr)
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
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let (pricing, _) = include_str!("../examples/checkout/checkout.php")
        .split_once("const MAX_RECORD_BYTES")
        .unwrap();
    fs::write(
        dir.join("main.php"),
        format!(
            "{pricing}\n{}",
            r#"
try { echo orderResponse($argv[1] ?? '{'); }
catch (JsonException $e) { echo $e->getMessage(); }
"#
        ),
    )
    .unwrap();
    ok(compiler(dir).args(["profile", "main.php", "counts"]));
    let report = build(dir);
    assert_eq!(report[0]["emit"], false);
    assert_eq!(report[1]["calls"], 0);
    assert_eq!(report[1]["reason"], "json_dependency");
    run(dir, &[], "phpc_native_2 fallback\nphpc_native_1 replay\n");
    run(
        dir,
        &[r#"{"items":[{"unit_cents":5000,"quantity":1}]}"#],
        "phpc_native_2 native\n",
    );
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

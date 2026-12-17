use std::fs;
use std::path::Path;
use std::process::Command;

fn write(root: &Path, file: &str, data: &str) {
    let path = root.join(file);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, data).unwrap();
}

fn fixture(root: &Path) {
    write(
        root,
        "composer.json",
        r#"{"require":{"demo/a":"*"},"autoload":{"psr-4":{"App\\":"src/"}}}"#,
    );
    write(
        root,
        "vendor/composer/installed.json",
        r#"{"packages":[
        {"name":"demo/a","require":{"demo/b":"*"},"autoload":{"files":["boot.php"]}},
        {"name":"demo/b","install-path":"../demo/b"}]}"#,
    );
    for f in [
        "ClassLoader.php",
        "autoload_real.php",
        "autoload_static.php",
    ] {
        write(root, &format!("vendor/composer/{f}"), "<?php");
    }
    write(
        root,
        "vendor/autoload.php",
        "<?php require __DIR__.'/demo/a/boot.php';",
    );
    write(
        root,
        "vendor/demo/a/boot.php",
        "<?php require __DIR__.'/../b/index.php';",
    );
    write(
        root,
        "vendor/demo/b/index.php",
        "<?php function number(){return 2;}",
    );
    write(
        root,
        "src/DoubleIt.php",
        r#"<?php declare(strict_types=1);
namespace App;
final class DoubleIt { public function times(int $x, int $y): int {return $x*$y;} }"#,
    );
    write(
        root,
        "other/shared.php",
        "<?php declare(strict_types=1); function plus(int $n): int {return $n+2;}",
    );
    write(
        root,
        "bin/tool",
        r#"<?php
require dirname(__DIR__).'/vendor/autoload.php';
require __DIR__.'/../other/shared.php';
require __DIR__.'/../src/DoubleIt.php';
echo plus((new App\DoubleIt)->times(number(),20))," ",file_get_contents(dirname(__DIR__).'/resources/views/message.blade.php'),"\n";
if (getenv('DEMO_INCLUDE')) require getenv('DEMO_INCLUDE');
"#,
    );
    write(root, "resources/views/message.blade.php", "done");
    for path in [
        ".env",
        "auth.json",
        "storage/logs/app.log",
        "bootstrap/cache/config.php",
        "vendor/demo/b/.env.local",
        "config/private.key",
    ] {
        write(root, path, "excluded");
    }
}

fn phpc() -> Command {
    Command::new(env!("CARGO_BIN_EXE_phpc"))
}

#[test]
fn tree_includes_transitive_dependencies_assets_and_native_methods() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().join("original");
    fixture(&root);
    let entry = root.join("bin/tool");
    let result = phpc().arg("discover").arg(&entry).output().unwrap();
    assert!(result.status.success(), "{result:?}");
    let report: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(report["packages"], serde_json::json!(["demo/a", "demo/b"]));
    assert_eq!(report["entry"], "bin/tool");
    assert_eq!(
        report["warnings"],
        serde_json::json!(["bin/tool:6 unresolved include expression"])
    );
    let out = dir.path().join("built");
    let mut build = phpc();
    build.args(["build", "--composer"]).arg(&entry).arg(&out);
    let built = build.output().unwrap();
    assert!(built.status.success(), "{built:?}");
    assert!(!build.output().unwrap().status.success());
    assert!(String::from_utf8_lossy(&built.stderr).contains("bin/tool:6"));
    let stock = Command::new("php")
        .arg("-n")
        .arg(entry)
        .env_remove("DEMO_INCLUDE")
        .output()
        .unwrap();
    assert_eq!(stock.stdout, b"42 done\n");
    fs::remove_dir_all(&root).unwrap();
    let moved = dir.path().join("new location");
    fs::rename(out, &moved).unwrap();
    for file in report["files"].as_array().unwrap() {
        let path = moved.join("app").join(file.as_str().unwrap());
        assert_ne!(fs::read(path).unwrap(), b"excluded");
    }
    let hybrid = Command::new("php")
        .current_dir(dir.path())
        .env_remove("DEMO_INCLUDE")
        .env("PHPC_TRACE", "1")
        .args([
            "-n",
            "-d",
            "extension=new location/native.so",
            "new location/app/bin/tool",
        ])
        .output()
        .unwrap();
    assert_eq!(hybrid.status, stock.status, "{hybrid:?}");
    assert_eq!(hybrid.stdout, stock.stdout);
    assert_eq!(
        hybrid.stderr,
        b"phpc_native_1 native\nphpc_native_0 native\n"
    );
}

#[test]
fn missing_packages_linked_trees_and_unresolved_includes_fail_discovery() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let fail = |expected: &str| {
        let output = phpc()
            .arg("discover")
            .arg(root.join("bin/tool"))
            .output()
            .unwrap();
        assert!(
            !output.status.success() && String::from_utf8_lossy(&output.stderr).contains(expected),
            "{output:?}"
        );
    };
    fs::remove_file(root.join("other/shared.php")).unwrap();
    fail("bin/tool:3 unresolved file: other/shared.php");
    write(root, "other/shared.php", "<?php");
    #[cfg(unix)]
    {
        std::os::unix::fs::symlink(root.join(".env"), root.join("src/Secret.php")).unwrap();
        fail("symlink");
        fs::remove_file(root.join("src/Secret.php")).unwrap();
    }
    fs::remove_file(root.join("vendor/demo/a/boot.php")).unwrap();
    fail("vendor/demo/a/boot.php");
    write(
        root,
        "vendor/composer/installed.json",
        r#"{"packages":[{"name":"demo/a","require":{"demo/missing":"*"}}]}"#,
    );
    fail("demo/a requires demo/missing");
    write(
        root,
        "vendor/composer/installed.json",
        r#"{"packages":[{"name":"demo/a","install-path":"../../../outside"}]}"#,
    );
    fail("escapes project");
}

#[test]
fn no_project_code_runs_during_discovery_and_stale_class_maps_are_reported() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    write(
        root,
        "vendor/composer/autoload_classmap.php",
        r#"<?php
file_put_contents('executed', 'bad');
return [
    'Gone' => $vendorDir . '/demo/b/Missing.php',
];
"#,
    );
    let output = phpc()
        .arg("discover")
        .arg(root.join("bin/tool"))
        .output()
        .unwrap();
    assert!(!output.status.success());
    assert!(String::from_utf8_lossy(&output.stderr).contains("vendor/demo/b/Missing.php"));
    assert!(!root.join("executed").exists());
}

#[cfg(target_os = "macos")]
#[test]
fn relocated_project_ignores_modified_or_injected_cache_entries() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    let app = root.join("original");
    fixture(&app);
    let scratch = root.join("scratch");
    fs::create_dir(&scratch).unwrap();
    write(
        &app,
        "bin/tool",
        r#"<?php
require dirname(__DIR__).'/vendor/autoload.php';
require dirname(__DIR__).'/src/DoubleIt.php';
if (file_exists(dirname(__DIR__).'/src/injected.php')) exit(12);
echo (new App\DoubleIt)->times(number(),21);
"#,
    );
    let result = phpc()
        .current_dir(&root)
        .args(["standalone", "--composer", "original/bin/tool", "tool"])
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    fs::remove_dir_all(&app).unwrap();
    let moved = root.join("moved executable");
    fs::rename(root.join("tool"), &moved).unwrap();
    let check = || {
        let run = Command::new(&moved)
            .current_dir(&root)
            .env_clear()
            .env("TMPDIR", &scratch)
            .env("PATH", "")
            .env("PHPC_TRACE", "1")
            .output()
            .unwrap();
        assert!(run.status.success(), "{run:?}");
        assert_eq!(run.stdout, b"42");
        assert_eq!(run.stderr, b"phpc_native_0 native\n");
    };
    check();
    let project = fs::read_dir(&scratch)
        .unwrap()
        .map(|f| f.unwrap().path().join("app"))
        .find(|p| p.is_dir())
        .unwrap();
    check();
    write(&project, "src/injected.php", "injected");
    check();
    fs::remove_file(project.join("src/injected.php")).unwrap();
    let path = project.join("vendor/demo/b/index.php");
    let script = fs::read_to_string(&path).unwrap();
    fs::write(&path, script.replace("return 2", "return 3")).unwrap();
    check();
    fs::rename(project.join("vendor/demo"), root.join("other")).unwrap();
    std::os::unix::fs::symlink(root.join("other"), project.join("vendor/demo")).unwrap();
    check();
}

#[test]
fn json_consumers_and_response_indices_follow_earlier_application_kernels() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    // other/shared.php sorts ahead of the decoder. Both its consumer and its
    // response helper now need the application-wide kernel index.
    write(
        root,
        "other/shared.php",
        "<?php declare(strict_types=1); function plus(int $n): int {return $n+2;}",
    );
    let decoder = include_str!("../examples/checkout/checkout.php")
        .split_once("const MAX_RECORD_BYTES")
        .unwrap()
        .0;
    write(root, "src/Orders.php", decoder);
    write(
        root,
        "bin/tool",
        r#"<?php
require dirname(__DIR__).'/other/shared.php';
require dirname(__DIR__).'/src/Orders.php';
echo orderResponse('{"items":[{"unit_cents":5000,"quantity":1}]}');
try {orderResponse('{');} catch (JsonException $error) {echo $error->getMessage();}
"#,
    );
    let result = phpc()
        .current_dir(root)
        .args(["build", "--composer", "bin/tool", "output"])
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    let run = Command::new("php")
        .current_dir(root)
        .env("PHPC_TRACE", "1")
        .args([
            "-n",
            "-d",
            "extension=output/native.so",
            "output/app/bin/tool",
        ])
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"{\"total_cents\":5000}\nSyntax error");
    assert_eq!(
        run.stderr,
        b"phpc_native_5 native\nphpc_native_5 fallback\nphpc_native_4 replay\n"
    );
}

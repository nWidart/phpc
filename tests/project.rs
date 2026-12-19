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

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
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
    // Force multiple verification batches. The vendor file altered below is
    // sorted after these entries and is checked by a worker.
    for index in 0..1024 {
        write(&app, &format!("vendor/demo/a/asset-{index:04}.txt"), "data");
    }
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
    let launch = |trace| {
        let mut command = Command::new(&moved);
        command
            .current_dir(&root)
            .env_clear()
            .env("TMPDIR", &scratch)
            .env("PATH", "")
            .env("PHPC_TRACE", "1");
        if trace {
            command.env("PHPC_CACHE_TRACE", "1");
        }
        let run = command.output().unwrap();
        assert!(run.status.success(), "{run:?}");
        assert_eq!(run.stdout, b"42");
        let stderr = String::from_utf8(run.stderr).unwrap();
        if !trace {
            assert_eq!(stderr, "phpc_native_0 native\n");
        }
        stderr
    };
    let check = || {
        launch(false);
    };
    let gate = std::sync::Barrier::new(4);
    let output = std::thread::scope(|scope| {
        let jobs: Vec<_> = (0..4)
            .map(|_| {
                scope.spawn(|| {
                    gate.wait();
                    launch(true)
                })
            })
            .collect();
        jobs.into_iter()
            .map(|job| job.join().unwrap())
            .collect::<String>()
    });
    let count = |expected: &str| output.lines().filter(|line| *line == expected).count();
    for tree in ["runtime", "native", "project"] {
        assert_eq!(
            count(&format!("phpc_cache phpc-{tree} published")),
            1,
            "{output}"
        );
        assert_eq!(
            count(&format!("phpc_cache phpc-{tree} verified")),
            3,
            "{output}"
        );
    }
    assert_eq!(count("phpc_native_0 native"), 4);
    assert_eq!(output.lines().count(), 16);
    // Three caches, each sealed by a launch that verified it in full.
    let names: Vec<_> = fs::read_dir(&scratch)
        .unwrap()
        .map(|f| f.unwrap().file_name().into_string().unwrap())
        .collect();
    assert_eq!(names.len(), 6, "{names:?}");
    assert_eq!(names.iter().filter(|n| n.ends_with(".seal")).count(), 3);
    let project = fs::read_dir(&scratch)
        .unwrap()
        .map(|f| f.unwrap().path().join("app"))
        .find(|p| p.is_dir())
        .unwrap();
    check();
    write(&project, "src/injected.php", "injected");
    assert!(launch(true).contains("phpc_cache phpc-project private\n"));
    fs::remove_file(project.join("src/injected.php")).unwrap();
    // A sealed file edited in place keeps its inode and size. Restoring its
    // modification time must not hide the change.
    let path = project.join("vendor/demo/b/index.php");
    let script = fs::read_to_string(&path).unwrap();
    let modified = fs::metadata(&path).unwrap().modified().unwrap();
    fs::write(&path, script.replace("return 2", "return 3")).unwrap();
    fs::File::options()
        .write(true)
        .open(&path)
        .unwrap()
        .set_modified(modified)
        .unwrap();
    assert!(launch(true).contains("phpc_cache phpc-project private\n"));
    fs::write(&path, &script).unwrap();
    check();
    let seal = project.parent().unwrap().with_extension("seal");
    fs::write(&seal, "garbage").unwrap();
    check();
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

#[cfg(target_os = "macos")]
#[test]
fn composer_vm_loads_only_requested_classes_and_keeps_path_sensitive_sources() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    let app = root.join("original");
    fixture(&app);
    let scratch = root.join("scratch");
    fs::create_dir(&scratch).unwrap();
    write(
        &app,
        "vendor/composer/autoload_classmap.php",
        r#"<?php
$vendorDir = __DIR__.'/..';
return [
    'Factor' => $vendorDir . '/demo/b/Factor.php',
    'Unused' => $vendorDir . '/demo/b/Unused.php',
    'Location' => $vendorDir . '/demo/b/Location.php',
    'Nested' => $vendorDir . '/demo/b/Nested.php',
];
"#,
    );
    // Cross the 256 KiB verification boundary in a VM module and in a
    // physical asset. A change in the final partial block must be detected.
    let large = "abcd".repeat(70_000);
    write(
        &app,
        "vendor/demo/b/Factor.php",
        &format!("<?php final class Factor {{ const VALUE = 2; const TEXT = '{large}'; }}"),
    );
    write(&app, "vendor/demo/b/data.txt", &large);
    write(&app, "vendor/demo/b/empty", "");
    write(
        &app,
        "vendor/demo/b/Unused.php",
        "<?php throw new Error('module executed'); class Unused {}",
    );
    write(
        &app,
        "vendor/demo/b/Location.php",
        "<?php class Location { const PATH = __dIr__; }",
    );
    write(
        &app,
        "vendor/demo/b/Nested.php",
        "<?php class Nested { function load($f) { require $f; } }",
    );
    write(
        &app,
        "bin/tool",
        r#"<?php
$map = require dirname(__DIR__).'/vendor/composer/autoload_classmap.php';
require_once $map['Factor'];
require_once dirname(__DIR__).'/vendor/demo/b/Factor.php';
require $map['Location'];
require dirname(__DIR__).'/src/DoubleIt.php';
echo (new App\DoubleIt)->times(Factor::VALUE, 21), ' ', basename(Location::PATH), PHP_EOL;
echo (new ReflectionClass(Factor::class))->getFileName(), PHP_EOL;
if (file_get_contents(Location::PATH.'/data.txt') !== Factor::TEXT ||
    file_get_contents(Location::PATH.'/empty') !== '') exit(10);
echo file_get_contents(dirname(__DIR__).'/resources/views/message.blade.php'), PHP_EOL;
"#,
    );
    let stock = Command::new("php")
        .current_dir(&root)
        .args(["-n", "original/bin/tool"])
        .output()
        .unwrap();
    assert!(stock.status.success(), "{stock:?}");
    let result = phpc()
        .current_dir(&root)
        .args(["standalone", "--composer-vm", "original/bin/tool", "tool"])
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert!(String::from_utf8_lossy(&result.stdout).contains("2 vendor VM modules"));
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
            .env("PHPC_VM_TRACE", "1")
            .output()
            .unwrap();
        assert!(run.status.success(), "{run:?}");
        assert_eq!(
            String::from_utf8_lossy(&run.stdout),
            String::from_utf8_lossy(&stock.stdout).replace(app.to_str().unwrap(), "/__phpc__")
        );
        assert_eq!(
            run.stderr,
            b"phpc_vm vendor/demo/b/Factor.php\nphpc_native_0 native\n"
        );
    };
    check();
    let project = fs::read_dir(&scratch)
        .unwrap()
        .map(|f| f.unwrap().path())
        .find(|p| p.join("modules.idx").is_file())
        .unwrap();
    let vendor = project.join("app/vendor/demo/b");
    assert!(!vendor.join("Factor.php").exists());
    assert!(!vendor.join("Unused.php").exists());
    assert!(vendor.join("Location.php").is_file());
    assert!(vendor.join("Nested.php").is_file());
    check();
    let data = vendor.join("data.txt");
    let mut changed = large.into_bytes();
    *changed.last_mut().unwrap() ^= 1;
    fs::write(&data, &changed).unwrap();
    check();
    assert_eq!(fs::read(&data).unwrap(), changed);
    *changed.last_mut().unwrap() ^= 1;
    fs::write(data, changed).unwrap();
    // A repeat launch reuses only the requested module. Contention or
    // invalid bytes force private extraction and leave the cache untouched.
    let cache = fs::read_dir(&scratch)
        .unwrap()
        .map(|f| f.unwrap().path())
        .find(|p| {
            p.is_dir()
                && p.file_name()
                    .unwrap()
                    .to_string_lossy()
                    .starts_with("phpc-modules-")
        })
        .unwrap();
    let system = fs::read_dir(&cache)
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .path();
    let module = system.join("__phpc__/vendor/demo/b/Factor.php.bin");
    assert!(!module.with_file_name("Unused.php.bin").exists());
    let original = fs::read(&module).unwrap();
    let timestamp = module.metadata().unwrap().modified().unwrap();
    check();
    assert_eq!(module.metadata().unwrap().modified().unwrap(), timestamp);
    let lock = fs::File::open(&cache).unwrap();
    lock.try_lock().unwrap();
    fs::remove_file(&module).unwrap();
    check();
    assert!(!module.exists());
    drop(lock);
    check();
    assert_eq!(fs::read(&module).unwrap(), original);
    assert!(original.len() > 256 * 1024);
    let mut corrupt = original.clone();
    *corrupt.last_mut().unwrap() ^= 1;
    fs::write(&module, &corrupt).unwrap();
    check();
    assert_eq!(fs::read(&module).unwrap(), corrupt);
    fs::remove_file(&module).unwrap();
    let extra = cache.join("unexpected");
    fs::write(&extra, "extra").unwrap();
    check();
    assert!(!module.exists());
    fs::remove_file(extra).unwrap();
    let elsewhere = root.join("elsewhere");
    fs::rename(&system, &elsewhere).unwrap();
    std::os::unix::fs::symlink(&elsewhere, &system).unwrap();
    check();
    assert!(!module.exists());
    fs::remove_file(&system).unwrap();
    fs::rename(&elsewhere, &system).unwrap();
    let archive = project.join("modules.bin");
    let bytes = fs::read(&archive).unwrap();
    assert!(bytes.len() < original.len() / 4);
    // Referencing the payload from both verification paths once emitted
    // two full copies of the archive into the same executable.
    let binary = fs::read(&moved).unwrap();
    assert_eq!(
        binary.windows(bytes.len()).filter(|w| *w == bytes).count(),
        1
    );
    fs::write(&archive, vec![0; bytes.len()]).unwrap();
    check();
    fs::remove_file(&module).unwrap();
    fs::write(&archive, bytes).unwrap();
    fs::write(project.join("modules.idx"), "0 1 bad.php\n").unwrap();
    check();
}

#[test]
fn laravel_modes_reject_an_unrecognized_framework_without_touching_the_installation() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let metadata = "vendor/composer/installed.json";
    let mut installed: serde_json::Value =
        serde_json::from_slice(&fs::read(root.join(metadata)).unwrap()).unwrap();
    installed["packages"]
        .as_array_mut()
        .unwrap()
        .push(serde_json::json!({"name":"laravel/framework","version":"v13.46.0"}));
    write(root, metadata, &installed.to_string());
    let file = "vendor/laravel/framework/src/Illuminate/Foundation/Application.php";
    let source = "<?php throw new Exception('must not execute');";
    write(root, file, source);
    for (flag, dir) in [
        ("--laravel-di", "di"),
        ("--laravel-http", "http"),
        ("--laravel-http=actions", "actions"),
        ("--laravel-http=session", "session"),
        ("--laravel-http=actions,session", "both"),
        ("--laravel-http=cookies", "cookies"),
        ("--laravel-http=history", "history"),
        ("--laravel-http=transients", "transients"),
        ("--laravel-http=pipeline", "pipeline"),
        ("--laravel-http=routes", "routes"),
        ("--laravel-http=wire", "wire"),
        ("--laravel-http=guards", "guards"),
        ("--laravel-http=factories", "factories"),
        ("--laravel-http=injected", "injected"),
        ("--laravel-http=gather", "gather"),
        ("--laravel-http=cors", "cors"),
        ("--laravel-http=dispatch", "dispatch"),
        ("--laravel-http=actions,session,cookies,history", "all"),
    ] {
        let result = phpc()
            .current_dir(root)
            .args(["build", "--composer", flag, "bin/tool", dir])
            .output()
            .unwrap();
        assert!(!result.status.success());
        assert!(String::from_utf8_lossy(&result.stderr).contains("original Laravel 13.46.0"));
        assert_eq!(fs::read_to_string(root.join(file)).unwrap(), source);
        assert!(!root.join(dir).join("native.so").exists());
    }
    let normal = phpc()
        .current_dir(root)
        .args(["build", "--composer", "bin/tool", "normal"])
        .output()
        .unwrap();
    assert!(normal.status.success(), "{normal:?}");
    assert_eq!(
        fs::read_to_string(root.join("normal/app").join(file)).unwrap(),
        source
    );
}

#[test]
fn resource_policy_cannot_remove_a_known_code_dependency() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    write(root, "extra.stub", "<?php return 42;");
    write(
        root,
        "bin/tool",
        "<?php require dirname(__DIR__).'/extra.stub';",
    );
    write(root, "vendor/demo/a/helper.md", "<?php return true;");
    write(
        root,
        "vendor/composer/installed.json",
        r#"{"packages":[{"name":"demo/a","autoload":{"files":["helper.md"]}}]}"#,
    );
    for file in ["extra.stub", "vendor/demo/a/helper.md"] {
        write(root, "policy.json", &format!(r#"{{"exclude":["{file}"]}}"#));
        let result = phpc()
            .current_dir(root)
            .args(["audit", "--policy", "policy.json", "bin/tool"])
            .output()
            .unwrap();
        assert!(!result.status.success());
        assert!(
            String::from_utf8_lossy(&result.stderr).contains(file),
            "{result:?}"
        );
    }
}

#[test]
fn view_roots_and_explicit_adapter_keep_generated_php_outside_the_project() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let app = root.join("app");
    fixture(&app);
    write(&app, "templates/order.tpl", "{{ total }}");
    write(
        &app,
        "views/label.phtml",
        "Label: <?php require __DIR__.'/../shared/text.inc'; ?>",
    );
    write(&app, "shared/text.inc", "<?php echo 'label';");
    write(
        root,
        "adapter.php",
        r#"<?php
file_put_contents(__DIR__.'/prepared', 'yes');
return static function (string $path, string $input): string {
    return '<?php throw new Exception("must not execute");';
};"#,
    );
    let initial = phpc()
        .current_dir(root)
        .args(["audit", "app/bin/tool"])
        .output()
        .unwrap();
    assert!(initial.status.success(), "{initial:?}");
    let report: serde_json::Value = serde_json::from_slice(&initial.stdout).unwrap();
    assert!(report["plan"]["blocked"]["templates/order.tpl"].is_string());
    assert!(!root.join("prepared").exists());
    write(
        root,
        "plan.json",
        std::str::from_utf8(&initial.stdout).unwrap(),
    );
    let prep = Command::new("php")
        .current_dir(root)
        .arg("-n")
        .arg(Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/templates/prepare.php"))
        .args(["app", "plan.json", "adapter.php", "compiled"])
        .output()
        .unwrap();
    assert!(prep.status.success() && prep.stderr.is_empty(), "{prep:?}");
    assert_eq!(prep.stdout, b"2 templates prepared\n");
    fs::remove_file(root.join("adapter.php")).unwrap();
    let checked = phpc()
        .current_dir(root)
        .args(["audit", "--policy", "compiled/policy.json", "app/bin/tool"])
        .output()
        .unwrap();
    assert!(checked.status.success(), "{checked:?}");
    let report: serde_json::Value = serde_json::from_slice(&checked.stdout).unwrap();
    let plan = &report["plan"];
    assert_eq!(plan["blocked"], serde_json::json!({}));
    for path in [
        "templates/order.tpl",
        "resources/views/message.blade.php",
        "views/label.phtml",
        "shared/text.inc",
    ] {
        assert!(
            plan["modules"]
                .as_array()
                .unwrap()
                .iter()
                .any(|file| file == path),
            "{path}: {plan}"
        );
    }
    assert_eq!(
        fs::read_to_string(app.join("templates/order.tpl")).unwrap(),
        "{{ total }}"
    );
}

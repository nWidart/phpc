#![cfg(target_os = "macos")]

use serde_json::{Value, json};
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::process::{Command, Output};

const ENTRY: &str = "original/main.php";
const DOC: &str = "lang/example.md";
const STUB: &str = "lang/model.stub";
const COMMAND: &str = "lang/command";

fn fixture(root: &Path) {
    let app = root.join("original");
    fs::create_dir_all(app.join("lang")).unwrap();
    fs::write(app.join("composer.json"), r#"{"name":"example/policy"}"#).unwrap();
    fs::write(app.join(DOC), "Example: `<?php echo 42;`").unwrap();
    fs::write(app.join(STUB), "<?php class {{ name }} {}").unwrap();
    fs::write(app.join(COMMAND), "<?php return 6 * 7;").unwrap();
    fs::write(app.join("lang/label.txt"), "items").unwrap();
    fs::write(app.join("lang/keep.md"), "other docs").unwrap();
    fs::write(
        app.join("main.php"),
        r#"<?php
require __DIR__.'/vendor/autoload.php';
$value = require __DIR__.'/lang/command';
echo file_get_contents(__DIR__.'/lang/label.txt'), ' ', $value, PHP_EOL;
echo json_encode([
    file_exists(__DIR__.'/lang/example.md'),
    file_exists(__DIR__.'/lang/model.stub'),
]), PHP_EOL;
"#,
    )
    .unwrap();
    let dump = Command::new("composer")
        .current_dir(&app)
        .env("COMPOSER_HOME", root.join("home"))
        .env("COMPOSER_DISABLE_NETWORK", "1")
        .env_remove("COMPOSER")
        .env_remove("COMPOSER_VENDOR_DIR")
        .args([
            "dump-autoload",
            "--no-interaction",
            "--no-plugins",
            "--no-scripts",
            "--no-dev",
        ])
        .output()
        .unwrap();
    assert!(dump.status.success(), "{dump:?}");
}

fn policy() -> Value {
    json!({"exclude": [DOC, STUB], "modules": [COMMAND]})
}

fn phpc(root: &Path, args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(root)
        .args(args)
        .output()
        .unwrap()
}

fn audit(root: &Path, policy: Value) -> Value {
    fs::write(root.join("policy.json"), policy.to_string()).unwrap();
    let report = phpc(root, &["audit", "--policy", "policy.json", ENTRY]);
    assert!(report.status.success(), "{policy}: {report:?}");
    let mut json: Value = serde_json::from_slice(&report.stdout).unwrap();
    json["plan"].take()
}

fn build(root: &Path, policy: &Value) -> Output {
    fs::write(root.join("policy.json"), policy.to_string()).unwrap();
    phpc(
        root,
        &[
            "standalone",
            "--composer-vm",
            "--no-source",
            "--policy",
            "policy.json",
            ENTRY,
            "tool",
        ],
    )
}

#[test]
fn offline_composer_fixture_runs_with_stock_php() {
    let dir = tempfile::tempdir().unwrap();
    fixture(dir.path());
    let stock = Command::new("php")
        .current_dir(dir.path())
        .args(["-n", ENTRY])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    assert_eq!(stock.stdout, b"items 42\n[true,true]\n");
}

#[test]
fn audit_only_reclassifies_explicit_paths() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);

    let exclusions = audit(root, json!({"exclude": [DOC, STUB]}));
    assert_eq!(exclusions["excluded"], json!([DOC, STUB]));
    assert!(exclusions["blocked"][COMMAND].is_string());
    let modules = audit(root, json!({"modules": [COMMAND]}));
    assert_eq!(modules["excluded"], json!([]));
    assert!(
        modules["modules"]
            .as_array()
            .unwrap()
            .contains(&json!(COMMAND))
    );
    for path in [DOC, STUB] {
        assert!(modules["blocked"][path].is_string(), "{path}: {modules}");
    }

    let plan = audit(root, policy());
    assert_eq!(plan["blocked"], json!({}));
    assert_eq!(plan["excluded"], json!([DOC, STUB]));
    let modules = plan["modules"].as_array().unwrap();
    let resources = plan["resources"].as_array().unwrap();
    for path in ["main.php", "vendor/autoload.php", COMMAND] {
        assert!(modules.iter().any(|file| file == path), "{path}: {plan}");
    }
    for path in ["lang/label.txt", "lang/keep.md"] {
        assert!(resources.iter().any(|file| file == path), "{path}: {plan}");
    }
    for path in [DOC, STUB] {
        assert!(!modules.iter().any(|file| file == path), "{path}: {plan}");
    }
    for path in [DOC, STUB, COMMAND] {
        assert!(!resources.iter().any(|file| file == path), "{path}: {plan}");
    }
}

#[test]
fn audit_rejects_invalid_policies() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let app = root.join("original");
    for (path, contents) in [
        ("lang/helper.php", "<?php return 1;"),
        ("lang/view.blade.php", "{{ $name }}"),
        ("lang/application.txt", "<?= 42 ?>"),
        ("outside-inventory.md", "not discovered"),
        ("lang/*.md", "literal wildcard filename"),
    ] {
        fs::write(app.join(path), contents).unwrap();
    }
    // A documentation suffix must never make the entry excludable.
    fs::copy(app.join("main.php"), app.join("entry.md")).unwrap();
    let entry = "original/entry.md";
    fs::write(root.join("policy.json"), "{}").unwrap();
    let baseline = phpc(root, &["audit", "--policy", "policy.json", entry]);
    assert!(baseline.status.success(), "{baseline:?}");
    let report: Value = serde_json::from_slice(&baseline.stdout).unwrap();
    for path in ["lang/view.blade.php", "lang/application.txt"] {
        assert!(report["plan"]["blocked"][path].is_string(), "{report}");
    }

    for invalid in [
        json!({"exclude": ["entry.md"]}),
        json!({"exclude": ["lang/helper.php"]}),
        json!({"exclude": ["lang/view.blade.php"]}),
        json!({"exclude": ["vendor/autoload.php"]}),
        json!({"exclude": ["vendor/composer/autoload_real.php"]}),
        json!({"exclude": ["lang/application.txt"]}),
        json!({"exclude": ["lang/label.txt"]}),
        json!({"exclude": [COMMAND]}),
        json!({"exclude": ["lang/missing.md"]}),
        json!({"exclude": ["outside-inventory.md"]}),
        json!({"exclude": [app.join(DOC)]}),
        json!({"exclude": ["lang"]}),
        json!({"exclude": ["lang/../lang/example.md"]}),
        json!({"exclude": ["lang/*.md"]}),
        json!({"modules": ["lang/missing"]}),
        json!({"modules": [app.join(COMMAND)]}),
        json!({"modules": ["lang/../lang/command"]}),
        json!({"modules": ["lang/*"]}),
        json!({"modules": ["lang"]}),
        json!({"exclude": [DOC], "modules": [DOC]}),
        json!({"exclude": [DOC, DOC]}),
        json!({"modules": [COMMAND, COMMAND]}),
        json!({"excludes": [DOC]}),
        json!({"exclude": DOC}),
        json!({"modules": [42]}),
        json!([]),
    ] {
        fs::write(root.join("policy.json"), invalid.to_string()).unwrap();
        let result = phpc(root, &["audit", "--policy", "policy.json", entry]);
        assert!(!result.status.success(), "{invalid}: {result:?}");
        assert!(!result.stderr.is_empty(), "{invalid}: {result:?}");
    }
}

#[test]
fn standalone_rejects_invalid_policy_without_publishing() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    // Each policy still resolves every source blocker in the fixture.
    for invalid in [
        json!({"exclude": [DOC, STUB, "vendor/autoload.php"], "modules": [COMMAND]}),
        json!({"exclude": [DOC, STUB], "modules": [COMMAND, COMMAND]}),
        json!({"exclude": [DOC, STUB], "modules": [COMMAND], "unknown": []}),
    ] {
        let result = build(root, &invalid);
        assert!(!result.status.success(), "{invalid}: {result:?}");
        assert!(!root.join("tool").try_exists().unwrap(), "{invalid}");
    }
}

fn assert_no_source(dir: &Path) {
    for entry in fs::read_dir(dir).unwrap() {
        let entry = entry.unwrap();
        let path = entry.path();
        if entry.file_type().unwrap().is_dir() {
            assert_no_source(&path);
        } else {
            assert!(entry.file_type().unwrap().is_file(), "{path:?}");
            let data = fs::read(&path).unwrap();
            assert!(
                !data
                    .windows(5)
                    .any(|tag| tag.eq_ignore_ascii_case(b"<?php")),
                "PHP source in {path:?}"
            );
            if path.extension().is_some_and(|ext| ext == "php") {
                assert!(data.is_empty(), "nonempty PHP placeholder {path:?}");
            }
        }
    }
}

#[test]
fn moved_standalone_dispatches_extensionless_module_and_omits_exclusions() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    fixture(&root);
    let built = build(&root, &policy());
    assert!(built.status.success(), "{built:?}");
    fs::remove_dir_all(root.join("original")).unwrap();
    fs::remove_file(root.join("policy.json")).unwrap();
    let dest = root.join("new location");
    fs::create_dir(&dest).unwrap();
    let moved = dest.join("command");
    fs::rename(root.join("tool"), &moved).unwrap();
    let scratch = tempfile::Builder::new()
        .permissions(fs::Permissions::from_mode(0o700))
        .tempdir_in(&root)
        .unwrap();
    let run = Command::new(moved)
        .current_dir(dest)
        .env_clear()
        .env("TMPDIR", scratch.path())
        .env("PATH", "")
        .env("PHPC_VM_TRACE", "1")
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"items 42\n[false,false]\n", "{run:?}");
    let trace = String::from_utf8(run.stderr).unwrap();
    assert!(
        trace.lines().any(|line| line == "phpc_vm lang/command"),
        "{trace}"
    );

    let project = fs::read_dir(scratch.path())
        .unwrap()
        .map(|entry| entry.unwrap().path())
        .find(|path| path.join("modules.idx").is_file())
        .expect("missing project cache in private TMPDIR");
    let app = project.join("app");
    for path in [DOC, STUB, COMMAND] {
        assert!(!app.join(path).try_exists().unwrap(), "{path}");
    }
    assert_eq!(fs::read(app.join("lang/label.txt")).unwrap(), b"items");
    assert_eq!(fs::read(app.join("lang/keep.md")).unwrap(), b"other docs");
    assert_no_source(&project);
}

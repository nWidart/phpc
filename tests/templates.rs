#![cfg(target_os = "macos")]

use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::fs;
use std::os::unix::fs::{PermissionsExt, symlink};
use std::path::Path;
use std::process::{Command, Output};

const ENTRY: &str = "original/main.php";
const POLICY: &str = "trusted/policy.json";
const VIEW: &str = "resources/views/welcome.tpl";
const BLADE: &str = "resources/views/order.blade.php";
const TWIG: &str = "resources/views/footer.twig";
const PARTIAL: &str = "resources/views/parts/person.phtml";
const SOURCE: &str = "{{ welcome_template_source }}";

fn fixture(root: &Path) {
    let app = root.join("original");
    fs::create_dir(root.join("trusted")).unwrap();
    fs::create_dir_all(app.join("resources/views/parts")).unwrap();
    fs::create_dir_all(app.join("lang")).unwrap();
    fs::write(app.join("composer.json"), r#"{"name":"example/views"}"#).unwrap();
    fs::write(app.join("lang/label.txt"), "Hello").unwrap();
    fs::write(app.join(VIEW), SOURCE).unwrap();
    fs::write(
        app.join(PARTIAL),
        r#"<b><?= htmlspecialchars($name, ENT_QUOTES, 'UTF-8') ?></b><?php ++$count; ?>"#,
    )
    .unwrap();
    fs::write(
        app.join("main.php"),
        r#"<?php
require __DIR__.'/vendor/autoload.php';
$dir = __DIR__.'/resources/views';
if (glob($dir.'/*.tpl') !== [$dir.'/welcome.tpl'] ||
    glob($dir.'/parts/*.phtml') !== [$dir.'/parts/person.phtml'] ||
    glob(__DIR__.'/lang/*.txt') !== [__DIR__.'/lang/label.txt'] ||
    (new SplFileInfo($dir.'/./welcome.tpl'))->getRealPath() !== $dir.'/welcome.tpl') {
    throw new Exception('Missing view, partial or asset');
}
function render(string $name): void {
    $count = 0;
    require __DIR__.'/resources/views/welcome.tpl';
    echo " ($count)\n";
}
render('<Ada & "Bob">');
render("O'Neil");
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

// Catch execution of either input even from a temporary staging tree.
fn execution_marker(root: &Path) -> String {
    let path = root.join("executed");
    let quoted = path
        .to_str()
        .unwrap()
        .replace('\\', "\\\\")
        .replace('\'', "\\'");
    format!("touch('{quoted}');")
}

fn instrument_view(root: &Path) -> String {
    let source = format!("{SOURCE}<?php {} ?>", execution_marker(root));
    fs::write(root.join("original").join(VIEW), &source).unwrap();
    source
}

fn compiled(root: &Path) -> String {
    format!(
        r#"<?php
/* trusted_render_source */
{}
echo basename(__FILE__), ' ', file_get_contents(__DIR__.'/../../lang/label.txt'), ' ';
require __DIR__.'/parts/person.phtml';
"#,
        execution_marker(root)
    )
}

fn template(root: &Path, path: &str, php: &str) -> Value {
    let source = fs::read(root.join("original").join(path)).unwrap();
    let digest = format!("{:x}", Sha256::digest(php));
    fs::write(root.join(format!("trusted/{digest}.php")), php).unwrap();
    json!({
        "path": path,
        "source_sha256": format!("{:x}", Sha256::digest(source)),
        "compiled_sha256": digest,
    })
}

fn phpc(root: &Path, args: &[&str]) -> Output {
    let result = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(root)
        .args(args)
        .output()
        .unwrap();
    assert!(!root.join("executed").try_exists().unwrap(), "{args:?}");
    result
}

fn write_policy(root: &Path, templates: &[Value]) {
    fs::write(
        root.join(POLICY),
        json!({ "templates": templates }).to_string(),
    )
    .unwrap();
}

fn audit(root: &Path) -> Output {
    phpc(root, &["audit", "--policy", POLICY, ENTRY])
}

fn build(root: &Path) -> Output {
    phpc(
        root,
        &[
            "standalone",
            "--composer-vm",
            "--no-source",
            "--policy",
            POLICY,
            ENTRY,
            "tool",
        ],
    )
}

fn plan(report: &Output) -> Value {
    assert!(report.status.success(), "{report:?}");
    let mut json: Value = serde_json::from_slice(&report.stdout).unwrap();
    json["plan"].take()
}

#[test]
fn audit_discovers_templates_and_only_maps_their_logical_paths() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    // Neither Blade nor Twig is explicitly included by the entry.
    let app = root.join("original");
    fs::write(app.join(BLADE), "Order {{ $id }}").unwrap();
    fs::write(app.join(TWIG), "{{ footer }}").unwrap();
    let default = plan(&phpc(root, &["audit", ENTRY]));
    assert!(default["blocked"][BLADE].is_string(), "{default}");

    let source = instrument_view(root);
    write_policy(
        root,
        &[
            template(root, VIEW, &compiled(root)),
            template(root, BLADE, "<?php echo 'Order';"),
            template(root, TWIG, "<?php echo 'Footer';"),
        ],
    );
    let plan = plan(&audit(root));
    assert_eq!(plan["blocked"], json!({}));
    let templates = plan["templates"].as_array().unwrap();
    let modules = plan["modules"].as_array().unwrap();
    let resources = plan["resources"].as_array().unwrap();
    assert_eq!(templates.len(), 3, "{plan}");
    for path in [VIEW, BLADE, TWIG] {
        assert!(templates.contains(&json!(path)), "{path}: {plan}");
        assert!(modules.contains(&json!(path)), "{path}: {plan}");
        assert!(!resources.contains(&json!(path)), "{path}: {plan}");
    }
    assert!(modules.contains(&json!(PARTIAL)), "{plan}");
    assert!(resources.contains(&json!("lang/label.txt")), "{plan}");
    assert_eq!(fs::read_to_string(app.join(VIEW)).unwrap(), source);
}

fn assert_rejected(root: &Path, case: &str, templates: &[Value]) {
    let path = templates.last().unwrap()["path"].as_str().unwrap();
    write_policy(root, templates);
    let report = audit(root);
    if report.status.success() {
        let plan = plan(&report);
        assert!(plan["blocked"][path].is_string(), "{case}: {plan}");
    }
    let result = build(root);
    assert!(!result.status.success(), "{case}: {result:?}");
    assert!(!root.join("tool").try_exists().unwrap(), "{case}");
}

#[test]
fn rejects_stale_hashes_and_linked_artifacts() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let view = template(root, VIEW, &compiled(root));
    for field in ["source_sha256", "compiled_sha256"] {
        let mut uppercase = view.clone();
        uppercase[field] = json!(view[field].as_str().unwrap().to_ascii_uppercase());
        assert_rejected(root, field, &[uppercase]);
    }
    let source = root.join("original").join(VIEW);
    fs::write(&source, "changed template").unwrap();
    assert_rejected(root, "stale source digest", std::slice::from_ref(&view));
    fs::write(source, SOURCE).unwrap();

    let digest = view["compiled_sha256"].as_str().unwrap();
    let artifact = root.join(format!("trusted/{digest}.php"));
    fs::write(&artifact, "<?php echo 'changed';").unwrap();
    assert_rejected(root, "stale compiled digest", std::slice::from_ref(&view));

    // The target bytes match the policy, so only the symlink is invalid.
    fs::remove_file(&artifact).unwrap();
    fs::write(root.join("trusted/target.php"), compiled(root)).unwrap();
    symlink("target.php", artifact).unwrap();
    assert_rejected(root, "linked artifact", std::slice::from_ref(&view));
}

#[test]
fn rejects_duplicate_undiscovered_and_php_paths() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let view = template(root, VIEW, &compiled(root));
    assert_rejected(root, "duplicate", &[view.clone(), view.clone()]);

    // Keep the valid view mapping and provide matching hashes for both extra paths.
    for path in ["undiscovered.tpl", "resources/views/helper.php"] {
        fs::write(root.join("original").join(path), "<?php return 1;").unwrap();
        let other = template(root, path, "<?php return 2;");
        assert_rejected(root, path, &[view.clone(), other]);
    }
}

#[test]
fn rejects_correctly_hashed_invalid_php_and_compiler_payloads() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    for php in [
        "<?php echo (;",
        "<?php __halt_compiler();payload",
        "raw {{ view }}",
    ] {
        assert_rejected(root, php, &[template(root, VIEW, php)]);
    }
}

// Stock PHP needs the precompiled bytes at the logical require path. Run this
// only after packaging, or in a separate fixture, to keep the policy input intact.
fn stock(root: &Path) -> Output {
    fs::write(root.join("original").join(VIEW), compiled(root)).unwrap();
    let run = Command::new("php")
        .current_dir(root)
        .args(["-n", ENTRY])
        .output()
        .unwrap();
    assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
    assert!(root.join("executed").is_file());
    assert_eq!(
        String::from_utf8_lossy(&run.stdout),
        "welcome.tpl Hello <b>&lt;Ada &amp; &quot;Bob&quot;&gt;</b> (1)\nwelcome.tpl Hello <b>O&#039;Neil</b> (1)\n"
    );
    run
}

#[test]
fn offline_fixture_renders_with_stock_php() {
    let dir = tempfile::tempdir().unwrap();
    fixture(dir.path());
    stock(dir.path());
}

fn assert_no_sources(dir: &Path) {
    for entry in fs::read_dir(dir).unwrap() {
        let entry = entry.unwrap();
        let path = entry.path();
        let kind = entry.file_type().unwrap();
        if kind.is_dir() {
            assert_no_sources(&path);
            continue;
        }
        assert!(kind.is_file(), "{path:?}");
        let bytes = fs::read(&path).unwrap();
        for marker in [
            SOURCE,
            "trusted_render_source",
            "<?php",
            "<?= htmlspecialchars",
        ] {
            assert!(
                !bytes.windows(marker.len()).any(|s| s == marker.as_bytes()),
                "found {marker} in {path:?}"
            );
        }
        if matches!(
            path.extension().and_then(|s| s.to_str()),
            Some("php" | "tpl" | "phtml")
        ) {
            assert!(bytes.is_empty(), "readable source at {path:?}");
        }
    }
}

#[test]
fn moved_standalone_renders_the_logical_template_twice_without_source() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    fixture(&root);
    let source = instrument_view(&root);
    write_policy(&root, &[template(&root, VIEW, &compiled(&root))]);
    let built = build(&root);
    assert!(built.status.success(), "{built:?}");
    assert_eq!(
        fs::read_to_string(root.join("original").join(VIEW)).unwrap(),
        source
    );
    let expected = stock(&root);
    fs::remove_file(root.join("executed")).unwrap();
    fs::remove_dir_all(root.join("original")).unwrap();
    fs::remove_dir_all(root.join("trusted")).unwrap();
    let dest = root.join("new location");
    fs::create_dir(&dest).unwrap();
    let moved = dest.join("render");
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
    assert_eq!(run.status, expected.status, "{run:?}");
    assert_eq!(run.stdout, expected.stdout, "{run:?}");
    assert!(root.join("executed").is_file());
    let trace = String::from_utf8(run.stderr).unwrap();
    for (path, count) in [("main.php", 1), (VIEW, 2), (PARTIAL, 2)] {
        let line = format!("phpc_vm {path}");
        assert_eq!(
            trace.lines().filter(|s| *s == line).count(),
            count,
            "{line}: {trace}"
        );
    }

    let project = fs::read_dir(scratch.path())
        .unwrap()
        .map(|entry| entry.unwrap().path())
        .find(|path| path.join("modules.idx").is_file())
        .expect("missing project cache in private TMPDIR");
    assert_eq!(
        fs::read(project.join("app/lang/label.txt")).unwrap(),
        b"Hello"
    );
    assert_no_sources(&project);
    for entry in fs::read_dir(scratch.path()).unwrap() {
        let entry = entry.unwrap();
        if entry.file_type().unwrap().is_dir()
            && entry
                .file_name()
                .to_string_lossy()
                .starts_with("phpc-modules-")
        {
            assert_no_sources(&entry.path());
        }
    }
}

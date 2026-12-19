#![cfg(target_os = "macos")]
// A resource policy may add exact project files that automatic Composer
// discovery cannot see: data read by path and PHP included from a computed
// path. Without the policy the default inventory must stay unchanged.

use serde_json::{Value, json};
use std::fs;
use std::os::unix::fs::{PermissionsExt, symlink};
use std::path::Path;
use std::process::{Command, Output};

const ENTRY: &str = "original/main.php";
const DATA: &str = "config/labels.ini";
const PARTIAL: &str = "partials/footer.php";
// Reached only through a literal include inside the explicit partial.
const NESTED: &str = "partials/name.php";
const STOCK: &[u8] = b"Receipt for\nThank you, Ada\n";

fn write(dir: &Path, file: &str, contents: &str) {
    let path = dir.join(file);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, contents).unwrap();
}

fn fixture(root: &Path) {
    let app = root.join("original");
    write(&app, "composer.json", r#"{"name":"example/include"}"#);
    write(
        &app,
        "config/app.php",
        "<?php return ['section' => 'receipt'];",
    );
    write(&app, DATA, "[receipt]\ntitle = \"Receipt for\"\n");
    write(
        &app,
        PARTIAL,
        "<?php return 'Thank you, ' . require __DIR__ . '/name.php';",
    );
    write(&app, NESTED, "<?php return 'Ada';");
    write(
        &app,
        "main.php",
        r#"<?php declare(strict_types=1);
require __DIR__ . '/vendor/autoload.php';
$config = require __DIR__ . '/config/app.php';
$mode = $argv[1] ?? 'all';
if ($mode !== 'code') {
    echo parse_ini_string(file_get_contents(__DIR__ . '/config/labels.ini'), true)[$config['section']]['title'], "\n";
}
if ($mode !== 'data') {
    $part = 'footer';
    echo include __DIR__ . "/partials/{$part}.php", "\n";
}
"#,
    );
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
    json!({"include": [PARTIAL, DATA]})
}

fn phpc(root: &Path, args: &[&str]) -> Output {
    let mut command = Command::new(env!("CARGO_BIN_EXE_phpc"));
    if let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") {
        command.env("PHPC_EMBED_RUNTIME", runtime);
    }
    command.current_dir(root).args(args).output().unwrap()
}

fn audit(root: &Path, policy: &Value) -> Output {
    fs::write(root.join("policy.json"), policy.to_string()).unwrap();
    phpc(root, &["audit", "--policy", "policy.json", ENTRY])
}

fn plan(root: &Path, policy: &Value) -> Value {
    let report = audit(root, policy);
    assert!(report.status.success(), "{policy}: {report:?}");
    serde_json::from_slice::<Value>(&report.stdout).unwrap()["plan"].take()
}

fn build(root: &Path, embedded: bool, policy: Option<&Value>) -> Output {
    let mut args = if embedded {
        vec!["standalone", "--embedded", "--composer"]
    } else {
        vec!["standalone", "--composer-vm", "--no-source"]
    };
    if let Some(policy) = policy {
        fs::write(root.join("policy.json"), policy.to_string()).unwrap();
        args.extend(["--policy", "policy.json"]);
    }
    args.extend([ENTRY, "tool"]);
    phpc(root, &args)
}

fn stock(root: &Path, mode: &str) -> Output {
    Command::new("php")
        .current_dir(root)
        .args(["-n", ENTRY, mode])
        .output()
        .unwrap()
}

fn contains(list: &Value, path: &str) -> bool {
    list.as_array().unwrap().iter().any(|v| v == path)
}

#[test]
fn stock_fixture_reads_data_and_computed_include() {
    let dir = tempfile::tempdir().unwrap();
    fixture(dir.path());
    let run = stock(dir.path(), "all");
    assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
    assert_eq!(run.stdout, STOCK);
}

#[test]
fn audit_adds_only_listed_paths_and_follows_their_literal_includes() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let app = root.join("original");
    write(&app, "bin/tool", "<?php return 1;");

    // Default discovery is unchanged: neither file is packaged.
    let default = plan(root, &json!({}));
    assert_eq!(default["included"], json!([]));
    for path in [DATA, PARTIAL, NESTED, "bin/tool"] {
        assert!(!contains(&default["modules"], path), "{path}: {default}");
        assert!(!contains(&default["resources"], path), "{path}: {default}");
    }

    let plan = plan(root, &policy());
    assert_eq!(plan["blocked"], json!({}));
    assert_eq!(plan["included"], json!([DATA, PARTIAL]));
    assert!(contains(&plan["resources"], DATA), "{plan}");
    for path in [PARTIAL, NESTED] {
        assert!(contains(&plan["modules"], path), "{path}: {plan}");
    }
    assert!(!contains(&plan["modules"], "bin/tool"), "{plan}");

    // An included extensionless script is still classified by `modules`.
    let script = self::plan(root, &json!({"include": ["bin/tool"]}));
    assert_eq!(
        script["blocked"]["bin/tool"],
        "PHP tag in an unclassified resource"
    );
    let script = self::plan(
        root,
        &json!({"include": ["bin/tool"], "modules": ["bin/tool"]}),
    );
    assert_eq!(script["blocked"], json!({}));
    assert!(contains(&script["modules"], "bin/tool"), "{script}");
}

#[test]
fn every_added_module_and_its_reached_modules_follow_literal_includes() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let app = root.join("original");
    // Each root is a module outside the default scan: a vendor path that is
    // not an installed package, a numbered PHP suffix and an extensionless
    // policy module. The second file of each pair is reached only literally.
    write(
        &app,
        "vendor/extra/footer.php",
        "<?php return require __DIR__ . '/nested.php';",
    );
    write(&app, "vendor/extra/nested.php", "<?php return 'ok';");
    write(
        &app,
        "partials/footer.php8",
        "<?php return require __DIR__ . '/nested8.php';",
    );
    // A cycle back to the root must end after one scan of each file.
    write(
        &app,
        "partials/nested8.php",
        "<?php require_once __DIR__ . '/footer.php8'; return 'ok';",
    );
    write(
        &app,
        "bin/tool",
        "<?php return require __DIR__ . '/tool-nested.php';",
    );
    write(&app, "bin/tool-nested.php", "<?php return 'ok';");
    // An installed package file is inventoried but never scanned by default.
    // Reached from an added partial, its own literal include is followed.
    write(
        &app,
        "vendor/acme/lib/loader.php",
        "<?php return require dirname(__DIR__) . '/../../extras/sibling.php';",
    );
    write(&app, "extras/sibling.php", "<?php return 'ok';");
    write(
        &app,
        "partials/vendor.php",
        "<?php return require dirname(__DIR__) . '/vendor/acme/lib/loader.php';",
    );
    write(
        &app,
        "vendor/composer/installed.json",
        r#"{"packages":[{"name":"acme/lib","version":"1.0.0","install-path":"../acme/lib"}]}"#,
    );
    // An installation must ship the class map's InstalledVersions target.
    write(&app, "vendor/composer/InstalledVersions.php", "<?php");
    let reached = [
        "vendor/extra/nested.php",
        "partials/nested8.php",
        "bin/tool-nested.php",
        "extras/sibling.php",
    ];
    // Default discovery and an unrelated addition reach none of them.
    for policy in [json!({}), json!({"include": [DATA]})] {
        let plan = plan(root, &policy);
        for path in reached {
            assert!(!contains(&plan["modules"], path), "{path}: {plan}");
            assert!(!contains(&plan["resources"], path), "{path}: {plan}");
        }
        assert!(
            contains(&plan["modules"], "vendor/acme/lib/loader.php"),
            "{plan}"
        );
    }
    for (policy, nested) in [
        (json!({"include": ["vendor/extra/footer.php"]}), reached[0]),
        (json!({"include": ["partials/footer.php8"]}), reached[1]),
        (
            json!({"include": ["bin/tool"], "modules": ["bin/tool"]}),
            reached[2],
        ),
        (json!({"include": ["partials/vendor.php"]}), reached[3]),
    ] {
        let plan = plan(root, &policy);
        assert_eq!(plan["blocked"], json!({}), "{policy}");
        assert!(contains(&plan["modules"], nested), "{policy}: {plan}");
        for other in reached.iter().filter(|p| **p != nested) {
            assert!(
                !contains(&plan["modules"], other),
                "{policy}: {other}: {plan}"
            );
        }
    }
}

#[test]
fn rejects_unsafe_or_ambiguous_include_paths() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    fixture(&root);
    let app = root.join("original");
    for file in [
        ".env",
        "auth.json",
        "keys/server.key",
        "storage/cache.txt",
        "node_modules/pkg/index.js",
        ".git/config",
        "notes.md",
    ] {
        write(&app, file, "secret");
    }
    write(&root, "outside.txt", "outside");
    // Automatic discovery rejects links in scanned directories such as config/.
    fs::create_dir(app.join("data")).unwrap();
    symlink(app.join(DATA), app.join("data/linked.ini")).unwrap();
    symlink(app.join("partials"), app.join("linked")).unwrap();
    let absolute = app.join(DATA).to_string_lossy().into_owned();

    for (invalid, reason) in [
        (json!({"include": [".env"]}), "excluded path: .env"),
        (json!({"include": ["auth.json"]}), "excluded path"),
        (json!({"include": ["keys/server.key"]}), "excluded path"),
        (json!({"include": ["storage/cache.txt"]}), "excluded path"),
        (
            json!({"include": ["node_modules/pkg/index.js"]}),
            "excluded path",
        ),
        (json!({"include": [".git/config"]}), "excluded path"),
        (
            json!({"include": ["data/linked.ini"]}),
            "symlink not supported",
        ),
        (
            json!({"include": ["linked/footer.php"]}),
            "symlink not supported",
        ),
        (json!({"include": ["partials"]}), "expected regular file"),
        (
            json!({"include": ["config/missing.ini"]}),
            "unresolved file",
        ),
        (
            json!({"include": ["config/*.ini"]}),
            "exact project-relative file",
        ),
        (
            json!({"include": ["./config/labels.ini"]}),
            "exact project-relative file",
        ),
        (
            json!({"include": ["config//labels.ini"]}),
            "exact project-relative file",
        ),
        (
            json!({"include": ["config/../config/labels.ini"]}),
            "exact project-relative file",
        ),
        (
            json!({"include": ["../outside.txt"]}),
            "path escapes project",
        ),
        (
            json!({"include": [absolute]}),
            "expected a relative project path",
        ),
        (
            json!({"include": ["Config/Labels.ini"]}),
            "spelling differs",
        ),
        (json!({"include": ["config/app.php"]}), "already discovered"),
        (json!({"include": ["main.php"]}), "already discovered"),
        (
            json!({"include": ["vendor/autoload.php"]}),
            "already discovered",
        ),
        (json!({"include": [DATA, DATA]}), "duplicate include path"),
        (
            json!({"include": ["notes.md"], "exclude": ["notes.md"]}),
            "both includes and excludes",
        ),
        (json!({"include": DATA}), "invalid type"),
        (json!({"include": [42]}), "invalid type"),
        (json!({"includes": [DATA]}), "unknown field"),
    ] {
        let result = audit(&root, &invalid);
        let stderr = String::from_utf8_lossy(&result.stderr);
        assert!(!result.status.success(), "{invalid}: {result:?}");
        assert!(stderr.contains(reason), "{invalid}: {stderr}");
        let built = build(&root, false, Some(&invalid));
        assert!(!built.status.success(), "{invalid}: {built:?}");
        assert!(!root.join("tool").try_exists().unwrap(), "{invalid}");
    }
}

#[test]
fn included_data_with_php_tags_still_blocks_the_build() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    write(
        &root.join("original"),
        "config/unsafe.ini",
        "title = \"<?php echo 1; ?>\"\n",
    );
    let policy = json!({"include": [DATA, PARTIAL, "config/unsafe.ini"]});
    let plan = plan(root, &policy);
    assert_eq!(
        plan["blocked"],
        json!({"config/unsafe.ini": "PHP tag in an unclassified resource"})
    );
    let built = build(root, false, Some(&policy));
    assert!(!built.status.success(), "{built:?}");
    assert!(
        String::from_utf8_lossy(&built.stderr)
            .contains("config/unsafe.ini: PHP tag in an unclassified resource"),
        "{built:?}"
    );
    assert!(!root.join("tool").try_exists().unwrap());
}

fn stream_failure(function: &str, path: &str, line: u32) -> String {
    format!(
        "\nWarning: {function}(/__phpc__/{path}): Failed to open stream: operation failed in /__phpc__/main.php on line {line}\n"
    )
}

// Build, delete the project and move the executable, then run each mode.
fn moved(embedded: bool, policy: Option<&Value>) -> Vec<(String, Output, Output)> {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    fixture(&root);
    let stock: Vec<_> = ["all", "data", "code"]
        .into_iter()
        .map(|mode| (mode, stock(&root, mode)))
        .collect();
    let built = build(&root, embedded, policy);
    assert!(built.status.success(), "{built:?}");
    fs::remove_dir_all(root.join("original")).unwrap();
    let dest = root.join("new location");
    fs::create_dir(&dest).unwrap();
    let tool = dest.join("receipt");
    fs::rename(root.join("tool"), &tool).unwrap();
    let scratch = tempfile::Builder::new()
        .permissions(fs::Permissions::from_mode(0o700))
        .tempdir_in(&root)
        .unwrap();
    stock
        .into_iter()
        .map(|(mode, stock)| {
            let run = Command::new(&tool)
                .arg(mode)
                .current_dir(&dest)
                .env_clear()
                .env("TMPDIR", scratch.path())
                .env("PATH", "")
                .output()
                .unwrap();
            (mode.to_owned(), stock, run)
        })
        .collect()
}

fn check_moved(embedded: bool) {
    // Positive control: the reviewed policy closes both gaps exactly.
    for (mode, stock, run) in moved(embedded, Some(&policy())) {
        assert!(
            stock.status.success() && stock.stderr.is_empty(),
            "{stock:?}"
        );
        assert_eq!(run.status, stock.status, "{mode}: {run:?}");
        assert_eq!(run.stdout, stock.stdout, "{mode}: {run:?}");
        assert_eq!(run.stderr, stock.stderr, "{mode}: {run:?}");
    }
    // Negative control: the default policy still omits both files.
    for (mode, _, run) in moved(embedded, Some(&json!({}))) {
        let stdout = String::from_utf8_lossy(&run.stdout);
        assert!(run.stderr.is_empty(), "{mode}: {run:?}");
        match mode.as_str() {
            "data" | "all" => {
                assert_eq!(run.status.code(), Some(255), "{mode}: {run:?}");
                assert!(
                    stdout.starts_with(&stream_failure("file_get_contents", DATA, 6)),
                    "{mode}: {stdout}"
                );
            }
            _ => {
                assert!(run.status.success(), "{mode}: {run:?}");
                assert!(
                    stdout.starts_with(&stream_failure("include", PARTIAL, 10)),
                    "{mode}: {stdout}"
                );
            }
        }
    }
}

#[test]
fn moved_composer_vm_matches_stock_with_included_paths() {
    check_moved(false);
}

#[test]
fn moved_embedded_matches_stock_with_included_paths() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping embedded include test: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    check_moved(true);
}

#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

use tempfile::TempDir;

fn fixture(entry: &str) -> Option<(TempDir, Command)> {
    let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping embedded extension test: PHPC_EMBED_RUNTIME is unset");
        return None;
    };
    let runtime = PathBuf::from(runtime).canonicalize().unwrap();
    let dir = tempfile::tempdir().unwrap();
    fs::create_dir(dir.path().join("src")).unwrap();
    // Keep extension names out of the PHP probe to avoid influencing selection.
    fs::write(
        dir.path().join("src/main.php"),
        format!("<?php\n{entry}\necho implode(PHP_EOL, get_loaded_extensions());\n"),
    )
    .unwrap();
    let mut build = Command::new(env!("CARGO_BIN_EXE_phpc"));
    build
        .current_dir(dir.path())
        .env("PHPC_EMBED_RUNTIME", runtime)
        .args(["standalone", "--embedded", "--auto-extensions"]);
    Some((dir, build))
}

fn linked_extensions(
    dir: &Path,
    mut build: Command,
    modules: &[&str],
    args: &[&str],
) -> BTreeSet<String> {
    let result = build
        .args(["src/main.php", "app"])
        .args(modules)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    fs::remove_dir_all(dir.join("src")).unwrap();
    let run = Command::new(dir.join("app"))
        .current_dir(dir)
        .env_clear()
        .args(args)
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    let loaded: BTreeSet<_> = String::from_utf8(run.stdout)
        .unwrap()
        .lines()
        .map(str::to_ascii_lowercase)
        .collect();
    assert!(
        loaded.contains("core"),
        "missing extension list: {loaded:?}"
    );
    loaded
}

fn assert_rejected(dir: &Path, mut build: Command, expected: &[&str]) {
    let result = build.args(["src/main.php", "app"]).output().unwrap();
    assert!(!result.status.success(), "{result:?}");
    assert!(!dir.join("app").try_exists().unwrap());
    let errors = String::from_utf8_lossy(&result.stderr);
    for text in expected {
        assert!(errors.contains(text), "missing {text:?} in {result:?}");
    }
}

#[test]
fn detects_classes_in_entry_and_functions_in_extra_modules() {
    let Some((dir, build)) = fixture(
        r#"require __DIR__ . '/helper.php';
$db = new SQLite3(':memory:');
if ($db->querySingle('SELECT 42') !== 42) exit(1);"#,
    ) else {
        return;
    };
    fs::write(
        dir.path().join("src/helper.php"),
        r#"<?php if (mb_strlen('café', 'UTF-8') !== 4) exit(2);"#,
    )
    .unwrap();
    let loaded = linked_extensions(dir.path(), build, &["helper.php"], &[]);
    assert!(
        loaded.contains("sqlite3") && loaded.contains("mbstring"),
        "{loaded:?}"
    );
    assert!(
        !loaded.contains("bcmath") && !loaded.contains("shmop"),
        "{loaded:?}"
    );
}

#[test]
fn scanner_keeps_scheme_like_local_paths_on_the_filesystem() {
    let Some((dir, mut build)) = fixture("echo bcadd('20', '22'), PHP_EOL;") else {
        return;
    };
    fs::rename(dir.path().join("src"), dir.path().join("php:")).unwrap();
    let result = build.args(["php://main.php", "app"]).output().unwrap();
    assert!(result.status.success(), "{result:?}");
    fs::remove_dir_all(dir.path().join("php:")).unwrap();
    let run = Command::new(dir.path().join("app")).output().unwrap();
    assert!(run.status.success(), "{run:?}");
    assert!(run.stdout.starts_with(b"42\n"));
}

#[test]
fn repeated_overrides_add_a_runtime_selected_driver_and_an_unused_extension() {
    let Some((dir, mut build)) = fixture(
        r#"$db = new PDO($argv[1]);
if ((int) $db->query('SELECT 42')->fetchColumn() !== 42) exit(1);"#,
    ) else {
        return;
    };
    build.args(["--extension", "pdo_sqlite", "--extension", "bcmath"]);
    let loaded = linked_extensions(dir.path(), build, &[], &["sqlite::memory:"]);
    for name in ["pdo", "pdo_sqlite", "bcmath"] {
        assert!(loaded.contains(name), "{loaded:?}");
    }
    assert!(!loaded.contains("shmop"), "{loaded:?}");
}

#[test]
fn rejects_unknown_override_before_publishing() {
    let Some((dir, mut build)) = fixture("") else {
        return;
    };
    build.args(["--extension", "phpc_unknown"]);
    assert_rejected(dir.path(), build, &["phpc_unknown"]);
}

enum ComposerCase {
    WithProvider,
    WithoutProvider,
    WithoutOptionalRequirements,
}

fn composer_fixture(case: ComposerCase) -> Option<(TempDir, Command)> {
    let (dir, mut build) = fixture("require __DIR__ . '/vendor/autoload.php';")?;
    let src = dir.path().join("src");
    fs::create_dir_all(src.join("vendor/composer")).unwrap();
    for file in [
        "vendor/autoload.php",
        "vendor/composer/ClassLoader.php",
        "vendor/composer/autoload_real.php",
        "vendor/composer/autoload_static.php",
    ] {
        fs::write(src.join(file), "<?php\n").unwrap();
    }
    let mut root = serde_json::json!({"name":"demo/root","require":{"demo/direct":"*"}});
    let mut direct = serde_json::json!({
        "name":"demo/direct", "type":"metapackage", "require":{"demo/transitive":"*"}
    });
    let mut transitive = serde_json::json!({
        "name":"demo/transitive", "type":"metapackage", "require":{"ext-phpc-missing":"*"}
    });
    if !matches!(case, ComposerCase::WithoutProvider) {
        direct["provide"] = serde_json::json!({"ext-phpc-missing":"*"});
    }
    if !matches!(case, ComposerCase::WithoutOptionalRequirements) {
        root["require"]["ext-bcmath"] = "*".into();
        transitive["require"]["ext-shmop"] = "*".into();
    }
    // Put the consumer before its provider to exercise order-independent resolution.
    let installed = serde_json::json!({"packages":[transitive, direct]});
    fs::write(src.join("composer.json"), root.to_string()).unwrap();
    fs::write(
        src.join("vendor/composer/installed.json"),
        installed.to_string(),
    )
    .unwrap();
    build.arg("--composer");
    Some((dir, build))
}

#[test]
fn composer_selects_unused_root_and_transitive_requirements_and_accepts_a_provider() {
    let Some((dir, build)) = composer_fixture(ComposerCase::WithProvider) else {
        return;
    };
    let loaded = linked_extensions(dir.path(), build, &[], &[]);
    assert!(
        loaded.contains("bcmath") && loaded.contains("shmop"),
        "{loaded:?}"
    );
}

#[test]
fn composer_omits_the_same_extensions_without_the_requirements() {
    let Some((dir, build)) = composer_fixture(ComposerCase::WithoutOptionalRequirements) else {
        return;
    };
    let loaded = linked_extensions(dir.path(), build, &[], &[]);
    assert!(
        !loaded.contains("bcmath") && !loaded.contains("shmop"),
        "{loaded:?}"
    );
}

#[test]
fn missing_composer_extension_reports_the_requiring_package_before_publishing() {
    let Some((dir, build)) = composer_fixture(ComposerCase::WithoutProvider) else {
        return;
    };
    assert_rejected(dir.path(), build, &["demo/transitive", "ext-phpc-missing"]);
}

#[test]
fn required_extension_dependencies_are_registered_recursively() {
    let Some((dir, build)) = fixture(
        r#"
$reader = new XMLReader();
if (!$reader->XML('<root/>') || !$reader->read() || $reader->name !== 'root') exit(2);
"#,
    ) else {
        return;
    };
    let loaded = linked_extensions(dir.path(), build, &[], &[]);
    for name in ["xmlreader", "dom", "libxml"] {
        assert!(loaded.contains(name), "{loaded:?}");
    }
    assert!(!loaded.contains("xmlwriter"), "{loaded:?}");
}

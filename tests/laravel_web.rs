#![cfg(any(target_os = "macos", target_os = "linux"))]

use serde_json::{Value, json};
use std::fs;
use std::path::Path;
use std::process::Command;

const ENTRY: &str = "public/index.php";
const VIEW: &str = "resources/views/home.blade.php";
const STUB: &str = "vendor/laravel/framework/src/Illuminate/Cache/Console/stubs/cache.stub";
const UNKNOWN: &str = "vendor/laravel/framework/other.stub";
const MANIFEST: &str = "public/build/manifest.json";

fn write(root: &Path, path: &str, data: &str) {
    let path = root.join(path);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, data).unwrap();
}

fn fixture() -> tempfile::TempDir {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    write(root, "composer.json", "{}");
    write(
        root,
        "vendor/composer/installed.json",
        r#"{"packages":[{"name":"laravel/framework"}]}"#,
    );
    for path in [
        ENTRY,
        "bootstrap/app.php",
        "vendor/autoload.php",
        "config/app.php",
        "vendor/composer/ClassLoader.php",
        "vendor/composer/autoload_real.php",
        "vendor/composer/autoload_static.php",
    ] {
        write(
            root,
            path,
            "<?php file_put_contents('executed', 'unsafe'); throw new Exception('executed');",
        );
    }
    write(root, STUB, "<?php class {{ name }} {}");
    write(
        root,
        VIEW,
        "@vite(['resources/js/app.js', 'resources/css/app.css'])",
    );
    dir
}

fn audit(root: &Path, options: &[&str]) -> Value {
    let report = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(root)
        .args(["audit", "--laravel"])
        .args(options)
        .arg(ENTRY)
        .output()
        .unwrap();
    assert!(report.status.success(), "{report:?}");
    assert!(!root.join("executed").exists());
    serde_json::from_slice(&report.stdout).unwrap()
}

#[test]
fn passive_laravel_inventory_only_applies_reviewed_paths() {
    let dir = fixture();
    let root = dir.path();
    write(root, UNKNOWN, "<?php other template");
    let report = audit(root, &[]);
    assert_eq!(report["blade"], json!([VIEW]));
    let plan = &report["plan"];
    assert_eq!(plan["excluded"], json!([STUB]));
    assert!(
        plan["blocked"][MANIFEST]
            .as_str()
            .unwrap()
            .contains("npm run build")
    );
    assert!(
        plan["blocked"][UNKNOWN]
            .as_str()
            .unwrap()
            .contains("PHP tag")
    );
    write(
        root,
        "policy.json",
        &json!({"exclude":[STUB, UNKNOWN]}).to_string(),
    );
    let reviewed = audit(root, &["--policy", "policy.json"]);
    assert_eq!(reviewed["plan"]["blocked"].as_object().unwrap().len(), 1);
    // A recognized include cannot be excluded even by the built-in policy.
    write(root, ENTRY, &format!("<?php require __DIR__.'/../{STUB}';"));
    let rejected = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(root)
        .args(["audit", "--laravel", ENTRY])
        .output()
        .unwrap();
    assert!(!rejected.status.success());
    assert!(String::from_utf8_lossy(&rejected.stderr).contains("known code dependencies"));
}

#[test]
fn laravel_entry_is_a_front_controller_in_public() {
    let dir = fixture();
    let root = dir.path();
    // A persistent worker entry beside public/index.php is accepted.
    for path in [
        "public/worker.php",
        "worker.php",
        "public/nested/worker.php",
    ] {
        write(root, path, "<?php throw new Exception('executed');");
    }
    let audit = |entry: &str| {
        Command::new(env!("CARGO_BIN_EXE_phpc"))
            .current_dir(root)
            .args(["audit", "--laravel", entry])
            .output()
            .unwrap()
    };
    let report = audit("public/worker.php");
    assert!(report.status.success(), "{report:?}");
    let report: Value = serde_json::from_slice(&report.stdout).unwrap();
    assert_eq!(report["entry"], "public/worker.php");
    for entry in ["worker.php", "public/nested/worker.php"] {
        let rejected = audit(entry);
        assert!(!rejected.status.success(), "{entry}");
        assert!(
            String::from_utf8_lossy(&rejected.stderr).contains("front controller in public/"),
            "{rejected:?}"
        );
    }
    assert!(!root.join("executed").exists());
}

#[test]
fn vite_checks_literal_entries_imports_and_only_servable_files() {
    let dir = fixture();
    let root = dir.path();
    write(
        root,
        MANIFEST,
        r#"{"resources/js/app.js":{"file":"assets/app.js","css":["assets/missing.css"],"imports":["_vendor.js"],"assets":[".private/logo.svg"]}}"#,
    );
    write(root, "public/build/.private/logo.svg", "hidden");
    write(root, "public/build/assets/app.js", "ok");
    let report = audit(root, &[]);
    let blocked = report["plan"]["blocked"].as_object().unwrap();
    assert_eq!(blocked.len(), 4, "{blocked:?}");
    for key in [
        "public/build/assets/missing.css",
        "public/build/.private/logo.svg",
        "public/build/manifest.json: _vendor.js",
        "public/build/manifest.json: resources/css/app.css",
    ] {
        assert!(blocked.contains_key(key), "{blocked:?}");
    }
    write(
        root,
        MANIFEST,
        r#"{"resources/js/app.js":{"file":"assets/app.js"},"resources/css/app.css":{"file":"assets/app.css"}}"#,
    );
    write(root, "public/build/assets/app.css", "body{}");
    assert_eq!(audit(root, &[])["plan"]["blocked"], json!({}));
    write(
        root,
        "public/build/fonts-manifest.json",
        r#"{"version":1,"families":{},"style":{"file":"../private.css"}}"#,
    );
    assert_eq!(
        audit(root, &[])["plan"]["blocked"]["public/build/../private.css"],
        "missing Vite font stylesheet"
    );
}

#[test]
fn web_build_requires_opt_in_and_checks_blockers_before_boot() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        return;
    }
    let dir = fixture();
    let root = dir.path();
    if std::env::var_os("PHPC_SERVER_LIB").is_none() {
        // Both failure paths must stop before linking.
        write(root, "unused.a", "");
    }
    let build = |flags: &[&str]| {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
        if root.join("unused.a").exists() {
            cmd.env("PHPC_SERVER_LIB", root.join("unused.a"));
        }
        let result = cmd
            .current_dir(root)
            .args(["build", "--web"])
            .args(flags)
            .args(["-o", "site"])
            .output()
            .unwrap();
        assert!(!result.status.success());
        assert!(!root.join("site").exists());
        assert!(!root.join("executed").exists());
        String::from_utf8(result.stderr).unwrap()
    };
    let ordinary = build(&[]);
    assert!(
        ordinary.contains("Blade template requires precompilation"),
        "{ordinary}"
    );
    let trusted = build(&["--trust-laravel"]);
    assert!(trusted.contains("missing Vite build"), "{trusted}");
    assert!(!trusted.contains("executed"), "{trusted}");
}

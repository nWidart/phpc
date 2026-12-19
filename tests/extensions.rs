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

fn run(dir: &Path, args: &[&str]) -> Output {
    phpc().current_dir(dir).args(args).output().unwrap()
}

fn success(out: Output) -> Vec<u8> {
    assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
    out.stdout
}

fn rejected(out: Output, diagnostic: &str) {
    assert!(!out.status.success() && out.stdout.is_empty(), "{out:?}");
    assert!(
        String::from_utf8_lossy(&out.stderr).contains(diagnostic),
        "{out:?}"
    );
}

#[test]
fn inventory_matches_the_selected_cli_without_ini_files() {
    // Check discovery against PHP independently, including the conditions
    // under which platform-specific fixture tests can skip a module.
    let report: Value =
        serde_json::from_slice(&success(run(Path::new("."), &["extensions"]))).unwrap();
    let stock = Command::new("php")
        .args([
            "-n",
            "-r",
            r#"
$modules = [];
foreach (['pdo','pdo_sqlite','sqlite3','mbstring','openssl','curl','intl','bcmath','calendar'] as $name) {
    $modules[$name] = extension_loaded($name) ? 'built-in' :
        (is_file(ini_get('extension_dir')."/$name.so") ? 'candidate' : 'missing');
}
echo json_encode($modules, JSON_THROW_ON_ERROR);"#,
        ])
        .output()
        .unwrap();
    let expected: Value = serde_json::from_slice(&success(stock)).unwrap();
    for (name, kind) in expected.as_object().unwrap() {
        let actual = &report["modules"][name]["kind"];
        if kind == "candidate" {
            assert!(actual == "shared" || actual == "incompatible", "{report}");
        } else {
            assert_eq!(actual, kind, "{name}");
        }
    }
}

#[test]
fn explicit_selection_and_disabled_default() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fs::write(
        root.join("main.php"),
        "<?php echo (int) extension_loaded('intl'), $argv[1];",
    )
    .unwrap();
    let report: Value = serde_json::from_slice(&success(run(root, &["extensions"]))).unwrap();
    let builtin = report["modules"]["intl"]["kind"] == "built-in";
    let out = success(run(root, &["run", "main.php", "--extensions"]));
    assert_eq!(out, format!("{}--extensions", u8::from(builtin)).as_bytes());
    for name in [
        "",
        "intl,INTL",
        "../intl",
        "intl.so",
        "opcache",
        "pdo,,curl",
    ] {
        rejected(
            run(root, &["run", "--extensions", name, "main.php"]),
            "unknown or duplicate",
        );
    }
    if builtin {
        return;
    }
    let inventory = || -> Value {
        serde_json::from_slice(&success(run(root, &["extensions", "--extension-dir", "."])))
            .unwrap()
    };
    let build = || {
        run(
            root,
            &[
                "pack",
                "--extensions",
                "intl",
                "--extension-dir",
                ".",
                "main.php",
                "bundle",
            ],
        )
    };
    assert_eq!(inventory()["modules"]["intl"]["kind"], "missing");
    rejected(build(), "missing PHP extension intl");
    fs::write(root.join("intl.so"), b"invalid image").unwrap();
    assert_eq!(inventory()["modules"]["intl"]["kind"], "incompatible");
    rejected(build(), "PHP extension probe failed");
    assert!(!root.join("bundle").exists());
}

#[test]
fn builtins_need_no_extra_files() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let report: Value = serde_json::from_slice(&success(run(root, &["extensions"]))).unwrap();
    if report["modules"]["pdo"]["kind"] != "built-in"
        || report["modules"]["pdo_sqlite"]["kind"] != "built-in"
    {
        return;
    }
    fs::write(
        root.join("main.php"),
        "<?php echo (new PDO('sqlite::memory:'))->query('SELECT 42')->fetchColumn();",
    )
    .unwrap();
    success(run(
        root,
        &["pack", "--extensions", "PDO_SQLITE", "main.php", "bundle"],
    ));
    fs::remove_file(root.join("main.php")).unwrap();
    assert_eq!(success(run(root, &["exec", "bundle"])), b"42");
    let file = root.join("bundle/manifest.json");
    let mut manifest: Value = serde_json::from_slice(&fs::read(&file).unwrap()).unwrap();
    assert_eq!(
        manifest["extensions"],
        json!({"required":["pdo","pdo_sqlite"], "shared":[], "files":{}})
    );
    assert!(!root.join("bundle/extensions").exists());
    manifest["extensions"]["shared"] = json!(["pdo"]);
    fs::write(&file, manifest.to_string()).unwrap();
    rejected(
        run(root, &["exec", "bundle"]),
        "invalid bundle extension requirements",
    );
}

#[cfg(target_os = "macos")]
mod macos {
    use super::*;
    const SELECT: &str = "intl,curl,openssl,mbstring,sqlite3,pdo_sqlite";
    const EXPECT: &str = "42 CAFÉ ok offline é 12,345\n";

    #[test]
    fn decimal_and_calendar_selection_survives_relocation() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        let report: Value = serde_json::from_slice(&success(run(root, &["extensions"]))).unwrap();
        let mut shared = Vec::new();
        for name in ["bcmath", "calendar"] {
            match report["modules"][name]["kind"].as_str() {
                Some("built-in") => (),
                Some("shared") => shared.push(name),
                Some("missing") => {
                    eprintln!("Decimal and calendar fixture requires {name}");
                    return;
                }
                _ => panic!("{report}"),
            }
        }
        fs::write(
            root.join("main.php"),
            include_str!("../compatibility/extensions/smoke.php"),
        )
        .unwrap();
        let expected = format!(
            "{} moved tool 100000000000000000000.00 42\n",
            report["version"].as_str().unwrap()
        );
        let select = "Calendar,BCMath";
        assert_eq!(
            success(run(
                root,
                &["run", "--extensions", select, "main.php", "moved tool"]
            )),
            expected.as_bytes()
        );
        success(run(
            root,
            &["pack", "--extensions", select, "main.php", "bundle"],
        ));
        fs::rename(root.join("bundle"), root.join("moved")).unwrap();
        fs::remove_file(root.join("main.php")).unwrap();
        let launch = || run(root, &["exec", "moved", "moved tool"]);
        assert_eq!(success(launch()), expected.as_bytes());
        let manifest: Value =
            serde_json::from_slice(&fs::read(root.join("moved/manifest.json")).unwrap()).unwrap();
        assert_eq!(
            manifest["extensions"]["required"],
            json!(["bcmath", "calendar"])
        );
        assert_eq!(manifest["extensions"]["shared"], json!(shared));
        for name in shared {
            let path = root.join(format!("moved/extensions/{name}.so"));
            let original = fs::read(&path).unwrap();
            fs::write(&path, "broken").unwrap();
            rejected(launch(), "bundle checksum mismatch");
            fs::write(&path, original).unwrap();
        }
    }

    fn fixture(root: &Path) -> bool {
        let report: Value = serde_json::from_slice(&success(run(root, &["extensions"]))).unwrap();
        let kind = &report["modules"]["intl"]["kind"];
        if kind == "missing" || kind == "built-in" {
            eprintln!("Shared-module test requires a PHP installation with intl.so");
            return false;
        }
        assert_eq!(kind, "shared", "{report}");
        fs::write(
            root.join("main.php"),
            include_str!("fixtures/extensions.php"),
        )
        .unwrap();
        true
    }

    #[test]
    fn moved_bundle_checks_module_and_libraries_before_execution() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        if !fixture(root) {
            return;
        }
        assert_eq!(
            success(run(root, &["run", "--extensions", SELECT, "main.php"])),
            EXPECT.as_bytes()
        );
        success(run(
            root,
            &[
                "pack",
                "--extensions",
                SELECT,
                "--files",
                "main.php",
                "bundle",
            ],
        ));
        fs::rename(root.join("bundle"), root.join("moved")).unwrap();
        fs::remove_file(root.join("main.php")).unwrap();
        let launch = || run(root, &["exec", "moved"]);
        assert_eq!(success(launch()), EXPECT.as_bytes());
        // Simulate a loader failure in the application process after the
        // separate PHP probe. A startup warning alone lets scripts execute.
        let guard = Command::new("php")
            .args([
                "-n",
                "-d",
                "display_errors=stderr",
                "-d",
                "zend_extension=opcache",
                "-d",
                "phpc.required[intl]=1",
                "-d",
            ])
            .arg(format!(
                "extension={}",
                root.join("moved/native.so").display()
            ))
            .args(["-r", "echo 'entered';"])
            .output()
            .unwrap();
        assert!(
            !guard.status.success() && !String::from_utf8_lossy(&guard.stdout).contains("entered"),
            "{guard:?}"
        );
        assert!(
            String::from_utf8_lossy(&guard.stderr)
                .contains("required PHP extension unavailable: intl"),
            "{guard:?}"
        );
        let meta = root.join("moved/manifest.json");
        let mut manifest: Value = serde_json::from_slice(&fs::read(&meta).unwrap()).unwrap();
        assert_eq!(manifest["format"], 6);
        assert!(
            manifest["extensions"]["shared"]
                .as_array()
                .unwrap()
                .contains(&json!("intl"))
        );
        let ext = root.join("moved/extensions");
        for name in ["intl.so", "lib0.dylib"] {
            let path = ext.join(name);
            let original = fs::read(&path).unwrap();
            fs::write(&path, "broken").unwrap();
            rejected(launch(), "bundle checksum mismatch");
            fs::remove_file(&path).unwrap();
            rejected(launch(), "cannot read bundle file");
            fs::write(&path, original).unwrap();
        }
        manifest["extensions"]["required"][0] = json!("../oops");
        fs::write(&meta, manifest.to_string()).unwrap();
        rejected(launch(), "unknown or duplicate");
    }

    #[test]
    fn relocated_standalone_includes_icu_and_recovers_from_cache_tampering() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        if !fixture(root) {
            return;
        }
        success(run(
            root,
            &["standalone", "--extensions", SELECT, "main.php", "tool"],
        ));
        fs::remove_file(root.join("main.php")).unwrap();
        let tmp = root.join("temp files");
        fs::create_dir(&tmp).unwrap();
        let binary = root.join("moved tool");
        fs::rename(root.join("tool"), &binary).unwrap();
        let launch = || {
            let out = Command::new("/usr/bin/sandbox-exec")
                .args(["-p", r#"(version 1)(allow default)(deny file-read* (subpath "/opt/homebrew") (subpath "/usr/local"))"#])
                .arg(&binary).current_dir(root).env_clear().env("TMPDIR", &tmp).env("PATH", "").env("PHPC_TRACE", "1")
                .output().unwrap();
            assert!(out.status.success(), "{out:?}");
            assert_eq!(out.stdout, EXPECT.as_bytes(), "{out:?}");
            assert_eq!(out.stderr, b"phpc_native_0 native\n");
        };
        launch();
        launch();
        let module = fs::read_dir(&tmp)
            .unwrap()
            .map(|e| e.unwrap().path().join("intl.so"))
            .find(|p| p.is_file())
            .unwrap();
        let mut bytes = fs::read(&module).unwrap();
        bytes[128] ^= 1;
        fs::write(&module, &bytes).unwrap();
        launch();
        assert_eq!(fs::read(&module).unwrap(), bytes);
    }
}

#[path = "extensions/embedded.rs"]
mod embedded;

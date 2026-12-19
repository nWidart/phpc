#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::fmt::Write;
use std::fs;
use std::path::Path;
use std::process::Command;

const HOT: &str = "static-marker-cbfe9117";
const EAGER: &str = "eager-marker-ef6c5101";
const DYNAMIC: &str = "dynamic-marker-1209a8b2";
const BYTES: usize = 384 * 1024;

fn payload(marker: &str) -> String {
    // Same literal length. Give the dynamic choice a slight advantage under
    // size-only ranking by making its first few KiB less compressible.
    let mut value = marker.to_owned();
    if marker == DYNAMIC {
        for i in 0..1024 {
            write!(value, "{i:04}").unwrap();
        }
    }
    value.push_str(&"Q".repeat(BYTES - value.len()));
    value
}

fn check(app: &Path, modules: &[&str], dynamic: &str, reached: &[&str]) {
    let root = app.parent().unwrap();
    let stock = Command::new("php")
        .current_dir(app)
        .env_remove("PHPC_BUILD_PROBE")
        .args(["-n", "main.php", dynamic])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let markers = reached.iter().copied().chain([DYNAMIC]);
    for marker in markers.clone() {
        assert!(String::from_utf8_lossy(&stock.stdout).contains(marker));
    }

    let probe = root.join("executed");
    let build = |name: &str, flags: &[&str]| {
        let out = root.join(name);
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
        cmd.current_dir(app)
            .env("PHPC_BUILD_PROBE", &probe)
            .args(["standalone", "--embedded"])
            .args(flags);
        if modules.is_empty() {
            cmd.arg("--composer");
        }
        let run = cmd
            .arg("main.php")
            .arg(&out)
            .args(modules)
            .output()
            .unwrap();
        assert!(run.status.success(), "{run:?}");
        assert!(!probe.exists(), "build executed application code");
        out
    };
    let packed = build("packed", &[]);
    // Enough for every reached literal, smaller modules and linker padding,
    // but never enough to also store the dynamic literal uncompressed.
    let cap = packed.metadata().unwrap().len() + (reached.len() * BYTES + 160 * 1024) as u64;
    let budget = format!("--binary-budget={cap}");
    let mut builds = vec![(build("automatic", &[&budget]), false)];
    if !modules.is_empty() {
        fs::write(root.join("hits.trace"), format!("phpc_vm {dynamic}\n")).unwrap();
        builds.push((
            build("traced", &[&budget, "--raw-modules=../hits.trace"]),
            true,
        ));
    }
    fs::remove_dir_all(app).unwrap();
    for (binary, traced) in builds {
        let bytes = fs::read(&binary).unwrap();
        assert!(bytes.len() as u64 <= cap);
        for marker in markers.clone() {
            assert_eq!(
                bytes.windows(marker.len()).any(|w| w == marker.as_bytes()),
                traced == (marker == DYNAMIC),
                "{binary:?}: {marker}"
            );
        }
        let run = Command::new(&binary)
            .current_dir(root)
            .env_clear()
            .arg(dynamic)
            .output()
            .unwrap();
        assert_eq!(run, stock, "{binary:?}");
    }
}

#[test]
fn explicit_transitive_includes_win_unless_a_trace_selects_another_module() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping embedded static includes: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let app = dir.path().join("app");
    fs::create_dir_all(app.join("src")).unwrap();
    fs::write(
        app.join("main.php"),
        r#"<?php
if ($probe = getenv('PHPC_BUILD_PROBE')) file_put_contents($probe, 'ran');
echo substr(require __DIR__.'/src/bridge.php', 0, 32);
echo substr(require __DIR__.'/'.$argv[1], 0, 32);
"#,
    )
    .unwrap();
    fs::write(
        app.join("src/bridge.php"),
        "<?php return require __DIR__.'/hot.php';",
    )
    .unwrap();
    for (name, marker) in [("src/hot.php", HOT), ("a.php", DYNAMIC)] {
        fs::write(
            app.join(name),
            format!("<?php return '{}';", payload(marker)),
        )
        .unwrap();
    }
    check(
        &app,
        &["a.php", "src/bridge.php", "src/hot.php"],
        "a.php",
        &[HOT],
    );
}

#[test]
fn composer_prioritizes_eager_files_and_aliased_psr4_classmap_dependencies() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping embedded Composer priorities: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let app = dir.path().join("app");
    fs::create_dir_all(app.join("src")).unwrap();
    fs::write(
        app.join("composer.json"),
        r#"{
        "name":"demo/static",
        "autoload":{"psr-4":{"Demo\\":"src/"},"classmap":["legacy.php"],"files":["boot.php"]}
    }"#,
    )
    .unwrap();
    fs::write(
        app.join("main.php"),
        r#"<?php
use Demo\Bridge as Selected;
require __DIR__.'/vendor/autoload.php';
$name = $argv[1];
echo substr(boot(), 0, 32), substr(Selected::VALUE, 0, 32), substr($name::VALUE, 0, 32);
"#,
    )
    .unwrap();
    fs::write(
        app.join("boot.php"),
        format!(
            r#"<?php
if ($probe = getenv('PHPC_BUILD_PROBE')) file_put_contents($probe, 'ran');
function boot() {{ return '{}'; }}
"#,
            payload(EAGER)
        ),
    )
    .unwrap();
    fs::write(
        app.join("src/Bridge.php"),
        r"<?php namespace Demo; class Bridge extends Base {}",
    )
    .unwrap();
    for (name, class, marker) in [("legacy.php", "Base", HOT), ("src/A.php", "A", DYNAMIC)] {
        fs::write(
            app.join(name),
            format!(
                "<?php namespace Demo; class {class} {{ public const VALUE = '{}'; }}",
                payload(marker)
            ),
        )
        .unwrap();
    }
    let dump = Command::new("composer")
        .current_dir(&app)
        .env("COMPOSER_HOME", dir.path().join("home"))
        .env("COMPOSER_DISABLE_NETWORK", "1")
        .env_remove("COMPOSER")
        .env_remove("COMPOSER_VENDOR_DIR")
        .args(["dump-autoload", "--no-plugins", "--no-scripts", "--no-dev"])
        .output();
    if matches!(&dump, Err(error) if error.kind() == std::io::ErrorKind::NotFound) {
        eprintln!("skipping Composer priorities without Composer");
        return;
    }
    let dump = dump.unwrap();
    assert!(dump.status.success(), "{dump:?}");
    check(&app, &[], r"Demo\A", &[HOT, EAGER]);
}

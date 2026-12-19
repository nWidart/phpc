#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::fs;
use std::process::Command;

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

#[test]
fn loader_checks_streams_and_rolls_back_the_arena() {
    let dir = tempfile::tempdir().unwrap();
    let exe = dir.path().join("loader");
    let build = Command::new("cc")
        .args([
            "-std=c11",
            "-O2",
            "tests/fixtures/embedded_loader.c",
            "-lz",
            "-o",
        ])
        .arg(&exe)
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    let run = Command::new(exe).env_clear().output().unwrap();
    assert!(run.status.success(), "{run:?}");
}

#[test]
fn linked_modules_fit_the_same_request_limit_as_raw_images() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping linked loader test: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    // Register the callback before loading. A later closure can itself grow
    // the arena by a whole block, obscuring the cost of the third require.
    fs::write(
        root.join("main.php"),
        r#"<?php
ini_set('memory_limit', $argv[1] ?? '8M');
$values = [];
register_shutdown_function(function () use (&$values) {
    echo ini_get('memory_limit'), ' ', implode(',', array_map('strlen', $values)), "\n";
});
for ($i = 0; $i < 3; $i++) {
    $values[] = require __DIR__.'/data.php';
}
"#,
    )
    .unwrap();
    let literal = "x".repeat(1792 * 1024);
    fs::write(root.join("data.php"), format!("<?php return '{literal}';")).unwrap();
    let stock = Command::new("php")
        .current_dir(root)
        .args(["-n", "main.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    assert_eq!(stock.stdout, b"8M 1835008,1835008,1835008\n");

    for name in ["packed", "raw"] {
        let build = phpc()
            .current_dir(root)
            .args(["standalone", "--embedded"])
            .args((name == "raw").then_some("--raw-modules"))
            .args(["main.php", name, "data.php"])
            .output()
            .unwrap();
        assert!(build.status.success(), "{build:?}");
    }
    // Two raw binaries could otherwise pass the same memory assertions.
    let size = |name| fs::metadata(root.join(name)).unwrap().len();
    assert!(size("packed") + 1024 * 1024 < size("raw"));
    fs::remove_file(root.join("main.php")).unwrap();
    fs::remove_file(root.join("data.php")).unwrap();
    for name in ["packed", "raw"] {
        let run = Command::new(root.join(name)).env_clear().output().unwrap();
        assert_eq!(run.status, stock.status, "{name}: {run:?}");
        assert_eq!(run.stdout, stock.stdout, "{name}");
        assert_eq!(run.stderr, stock.stderr, "{name}");

        let limited = Command::new(root.join(name))
            .env_clear()
            .arg("4M")
            .output()
            .unwrap();
        assert_eq!(limited.status.code(), Some(255), "{name}: {limited:?}");
        let errors = [limited.stdout, limited.stderr].concat();
        assert!(
            String::from_utf8_lossy(&errors)
                .contains("Allowed memory size of 4194304 bytes exhausted")
        );
    }
}

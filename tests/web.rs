#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::process::Command;

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

#[test]
fn web_build_rejects_bad_inputs_before_linking() {
    let dir = tempfile::tempdir().unwrap();
    for (args, message) in [
        (vec![], "expected phpc build --web"),
        (vec!["-o", "site"], "no public/index.php"),
        (vec!["--unknown", "-o", "site"], "expected phpc build --web"),
        (
            vec!["--composer", "index.php", "lib.php", "-o", "site"],
            "discover modules automatically",
        ),
        (
            vec!["index.php", "-o", "a", "-o", "site"],
            "expected phpc build --web",
        ),
        (vec!["index.php", "-o", "site"], "set PHPC_EMBED_RUNTIME"),
    ] {
        let out = phpc()
            .current_dir(dir.path())
            .env_remove("PHPC_EMBED_RUNTIME")
            .args(["build", "--web"])
            .args(args)
            .output()
            .unwrap();
        assert!(!out.status.success());
        assert!(
            String::from_utf8_lossy(&out.stderr).contains(message),
            "{out:?}"
        );
        assert!(!dir.path().join("site").exists());
    }
}

#[test]
fn relocated_web_executables() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping HTTP integration: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    assert!(
        Command::new("python3")
            .args(["tests/fixtures/web/verify.py", env!("CARGO_BIN_EXE_phpc")])
            .env("PHPC_COST_MODEL", "0")
            .status()
            .unwrap()
            .success()
    );
}

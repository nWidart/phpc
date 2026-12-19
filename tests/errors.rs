use std::fs;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

fn stderr(args: &[&str], path: Option<&str>) -> String {
    let dir = tempfile::tempdir().unwrap();
    fs::write(
        dir.path().join("sum.php"),
        "<?php\ndeclare(strict_types=1);\nfunction add(int $a, int $b): int { return $a + $b; }\n",
    )
    .unwrap();
    let mut cmd = phpc();
    cmd.current_dir(dir.path()).args(args);
    if let Some(path) = path {
        cmd.env("PATH", path);
    }
    let output = cmd.output().unwrap();
    assert_eq!(output.status.code(), Some(1), "{output:?}");
    String::from_utf8(output.stderr).unwrap()
}

#[test]
fn missing_paths_are_named() {
    for args in [
        &["inspect", "missing.php"][..],
        &["run", "missing.php"],
        &["discover", "missing.php"],
    ] {
        assert_eq!(
            stderr(args, None),
            "phpc: cannot read missing.php: No such file or directory (os error 2)\n",
            "{args:?}"
        );
    }
    assert_eq!(
        stderr(&["build", "sum.php", "absent/dist"], None),
        "phpc: cannot create absent/dist: No such file or directory (os error 2)\n"
    );
}

#[test]
fn missing_php_is_named() {
    let empty = tempfile::tempdir().unwrap();
    let err = stderr(&["inspect", "sum.php"], empty.path().to_str());
    assert!(
        err.ends_with("phpc: php is not on PATH. Install a PHP 8.3 or 8.4 NTS CLI.\n"),
        "{err}"
    );
}

#[test]
fn compile_requires_an_input_and_named_output() {
    for args in [
        &["compile", "sum.php"][..],
        &["compile", "sum.php", "--out", "sum"],
        &["compile", "--composer", "-o", "sum"],
    ] {
        assert!(stderr(args, None).contains("usage: phpc compile"));
    }
}

#[cfg(unix)]
#[test]
fn missing_native_tools_and_rejected_modules_fail_before_user_code() {
    use std::os::unix::fs::PermissionsExt;
    let bin = tempfile::tempdir().unwrap();
    let script = |name: &str, body: &str| {
        let path = bin.path().join(name);
        fs::write(&path, format!("#!/bin/sh\n{body}\n")).unwrap();
        fs::set_permissions(path, fs::Permissions::from_mode(0o755)).unwrap();
    };
    let php = Command::new("php")
        .args(["-n", "-r", "echo PHP_BINARY;"])
        .output()
        .unwrap();
    std::os::unix::fs::symlink(
        String::from_utf8(php.stdout).unwrap(),
        bin.path().join("php"),
    )
    .unwrap();
    let path = bin.path().to_str();
    let args = ["run", "sum.php"];
    assert!(stderr(&args, path).contains("cannot run php-config"));
    script("php-config", "echo -I/unused");
    assert!(stderr(&args, path).contains("cannot run C compiler cc"));
    // PHP accepts an invalid extension with a warning and would exit zero.
    script("cc", ": > native.so");
    for args in [&args[..], &["build", "sum.php", "dist"]] {
        assert!(stderr(args, path).contains("PHP could not load native.so"));
    }
}

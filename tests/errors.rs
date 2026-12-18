use std::fs;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn stderr(args: &[&str], path: Option<&str>) -> String {
    let dir = tempfile::tempdir().unwrap();
    fs::write(
        dir.path().join("sum.php"),
        "<?php\ndeclare(strict_types=1);\nfunction add(int $a, int $b): int { return $a + $b; }\n",
    )
    .unwrap();
    let mut cmd = Command::new(PHPC);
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

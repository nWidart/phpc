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

#[test]
fn help_and_version_work_without_php_or_a_working_sdk() {
    let dir = tempfile::tempdir().unwrap();
    let bin = dir.path().join("bin");
    fs::create_dir(&bin).unwrap();
    fs::write(dir.path().join("sdk.json"), "{}").unwrap();
    let compiler = bin.join("phpc");
    fs::copy(PHPC, &compiler).unwrap();
    let run = |arg: &str| {
        let output = Command::new(&compiler)
            .arg(arg)
            .env_remove("PHPC_EMBED_RUNTIME")
            .env("PATH", &bin)
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        String::from_utf8(output.stdout).unwrap()
    };
    let version = format!("phpc {}\n", env!("CARGO_PKG_VERSION"));
    assert_eq!(run("--version"), version);
    assert_eq!(run("-V"), version);
    let help = run("--help");
    assert_eq!(run("-h"), help);
    assert!(help.starts_with(&version));
    for name in [
        "doctor",
        "run <script.php>",
        "compile <script.php> -o",
        "serve",
    ] {
        assert!(help.contains(name), "{help}");
    }
}

#[test]
fn generated_extension_reports_the_compiler_version() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("version.php");
    fs::write(
        &script,
        r#"<?php
declare(strict_types=1);
function add(int $x, int $y): int { return $x + $y; }
echo phpversion('phpc'), ' ', add(40, 2);
"#,
    )
    .unwrap();
    let output = phpc()
        .arg("run")
        .arg(script)
        .env_remove("PHPC_EMBED_RUNTIME")
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    assert_eq!(
        output.stdout,
        concat!(env!("CARGO_PKG_VERSION"), " 42").as_bytes()
    );
}

#[test]
fn doctor_checks_native_execution_without_touching_the_project() {
    let project = tempfile::tempdir().unwrap();
    let script = project.path().join("sum.php");
    fs::write(&script, "<?php exit(1);").unwrap();
    let output = phpc()
        .arg("doctor")
        .current_dir(project.path())
        .env_remove("PHPC_EMBED_RUNTIME")
        .output()
        .unwrap();
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    let report = String::from_utf8(output.stdout).unwrap();
    for check in [
        "NTS",
        "with tokenizer",
        "OK  phpc run",
        "SKIP  phpc compile",
    ] {
        assert!(report.contains(check), "{report}");
    }
    assert_eq!(fs::read_to_string(script).unwrap(), "<?php exit(1);");
    assert_eq!(fs::read_dir(project.path()).unwrap().count(), 1);
}

#[test]
fn doctor_reports_missing_php_and_broken_runtime_overrides() {
    let empty = tempfile::tempdir().unwrap();
    let mut doctor = phpc();
    doctor.arg("doctor").env("PHPC_EMBED_RUNTIME", empty.path());
    let output = doctor.output().unwrap();
    assert_eq!(output.status.code(), Some(1), "{output:?}");
    assert!(
        String::from_utf8_lossy(&output.stderr).contains("PHPC_EMBED_RUNTIME"),
        "{output:?}"
    );
    let output = doctor.env("PATH", empty.path()).output().unwrap();
    assert_eq!(output.status.code(), Some(1), "{output:?}");
    assert!(
        String::from_utf8_lossy(&output.stderr).contains("cannot run php"),
        "{output:?}"
    );
}

#[cfg(unix)]
#[test]
fn doctor_rejects_correct_output_without_a_native_trace() {
    use std::env;
    use std::os::unix::fs::PermissionsExt;
    let bin = tempfile::tempdir().unwrap();
    let wrapper = bin.path().join("php");
    // Run the real CLI and tokenizer but suppress the native trace.
    fs::write(
        &wrapper,
        "#!/bin/sh\nunset PHPC_TRACE\nPATH=\"$REAL_PATH\"\nexec php \"$@\"\n",
    )
    .unwrap();
    fs::set_permissions(&wrapper, fs::Permissions::from_mode(0o755)).unwrap();
    let path = env::var_os("PATH").unwrap();
    let wrappers = std::iter::once(bin.path().to_owned()).chain(env::split_paths(&path));
    let output = phpc()
        .arg("doctor")
        .env_remove("PHPC_EMBED_RUNTIME")
        .env("PATH", env::join_paths(wrappers).unwrap())
        .env("REAL_PATH", path)
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(1), "{output:?}");
    assert!(
        String::from_utf8_lossy(&output.stderr).contains("native trace"),
        "{output:?}"
    );
}

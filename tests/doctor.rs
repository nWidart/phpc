#![cfg(unix)]

use std::env;
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::process::Command;

const TOOLS: &str = if cfg!(target_os = "macos") {
    "Xcode Command Line Tools"
} else {
    "build-essential"
};

fn tool(bin: &Path, name: &str, body: &str) {
    let path = bin.join(name);
    fs::write(&path, format!("#!/bin/sh\n{body}\n")).unwrap();
    fs::set_permissions(path, fs::Permissions::from_mode(0o755)).unwrap();
}

fn doctor(bin: &Path) -> Command {
    let path = env::var_os("PATH").unwrap();
    let paths = std::iter::once(bin.to_owned()).chain(env::split_paths(&path));
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.arg("doctor")
        .current_dir(bin)
        .env_remove("PHPC_EMBED_RUNTIME")
        .env("TMPDIR", bin)
        .env("PATH", env::join_paths(paths).unwrap())
        .env("REAL_PATH", path);
    cmd
}

fn failure(cmd: &mut Command, expected: &[&str]) {
    let output = cmd.output().unwrap();
    assert_eq!(output.status.code(), Some(1), "{output:?}");
    let report = String::from_utf8(output.stdout).unwrap();
    assert!(
        !report.contains("SKIP") && !report.contains("OK  phpc compile"),
        "{report}"
    );
    let error = String::from_utf8(output.stderr).unwrap();
    for text in expected {
        assert!(error.contains(text), "missing {text:?} in {error}");
    }
}

#[test]
fn paths_with_spaces_and_no_selected_sdk() {
    let dir = tempfile::Builder::new()
        .prefix("doctor tools ")
        .tempdir()
        .unwrap();
    tool(
        dir.path(),
        "cc",
        r#"
: > "$PROBE_LOG"
PATH="$REAL_PATH" exec cc "$@"
"#,
    );
    let marker = dir.path().join("cc ran");
    let output = doctor(dir.path())
        .env("PROBE_LOG", &marker)
        .output()
        .unwrap();
    assert!(marker.is_file(), "doctor bypassed the compiler on PATH");
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    let report = String::from_utf8(output.stdout).unwrap();
    assert!(
        report.contains("OK  phpc run\nSKIP  phpc compile (no SDK selected"),
        "{report}"
    );
}

#[test]
fn missing_and_mismatched_runtime_are_distinct_failures() {
    let dir = tempfile::tempdir().unwrap();
    let runtime = dir.path().join("wrong runtime");
    let mut cmd = doctor(dir.path());
    cmd.env("PHPC_EMBED_RUNTIME", &runtime);
    failure(
        &mut cmd,
        &[
            "cannot open PHPC_EMBED_RUNTIME",
            "wrong runtime",
            "runtime root",
        ],
    );
    fs::create_dir(&runtime).unwrap();
    failure(&mut cmd, &["missing embedded.version", "runtime root"]);
    fs::write(runtime.join("embedded.version"), "wrong-target-v3").unwrap();
    failure(
        &mut cmd,
        &[
            "unsupported embedded PHP toolchain wrong-target-v3",
            "Unset PHPC_EMBED_RUNTIME",
            "OS and architecture",
        ],
    );
    // A current SDK that fails verification needs a reinstall, not another variable.
    let system = if cfg!(target_os = "macos") {
        "darwin"
    } else {
        "linux"
    };
    let version = format!("phpc-8.4.29-{system}-{}-v3", std::env::consts::ARCH);
    fs::write(runtime.join("embedded.version"), version).unwrap();
    let whole = dir.path().join("runtime");
    fs::rename(&runtime, &whole).unwrap();
    failure(
        cmd.env("PHPC_EMBED_RUNTIME", &whole),
        &[
            "invalid phpc SDK",
            "Reinstall the SDK",
            "reinstall-a-changed-sdk",
        ],
    );
}

#[test]
fn missing_compiler_and_missing_php_headers() {
    let dir = tempfile::tempdir().unwrap();
    let bin = dir.path();
    tool(bin, "php", r#"PATH="$REAL_PATH" exec php "$@""#);
    let mut cmd = doctor(bin);
    failure(
        cmd.env("PATH", bin),
        &["cannot run php-config", "development headers"],
    );
    tool(bin, "php-config", "exit 1");
    failure(
        &mut cmd,
        &["php-config --includes failed", "same PHP installation"],
    );
    tool(bin, "php-config", "echo -nostdinc");
    failure(&mut cmd, &["cannot run C compiler cc", TOOLS]);
    // Let the real C compiler report its first missing include.
    failure(
        &mut doctor(bin),
        &["php.h", "Missing PHP headers", "php-config --includes"],
    );
}

#[test]
fn compiler_diagnostics_keep_the_cause_and_suggest_the_right_tool() {
    let dir = tempfile::tempdir().unwrap();
    tool(dir.path(), "cc", r#"echo "$DIAGNOSTIC" >&2; exit 1"#);
    let mut cmd = doctor(dir.path());
    for (diagnostic, hint) in [
        ("collect2: fatal error: cannot find ‘ld’", "Missing linker"),
        ("collect2: fatal error: cannot find 'ld'", "Missing linker"),
        (
            r#"clang: error: unable to execute command: Executable "ld" doesn't exist!"#,
            "Missing linker",
        ),
        (
            "/usr/bin/ld: cannot find -lonig: No such file or directory",
            "development package",
        ),
        (
            "ld.lld: error: unable to find library -lz",
            "development package",
        ),
        ("ld: library 'System' not found", "xcrun --show-sdk-path"),
        ("ld: library not found for -lz", "xcrun --show-sdk-path"),
    ] {
        failure(cmd.env("DIAGNOSTIC", diagnostic), &[diagnostic, hint]);
    }
    failure(
        cmd.env(
            "DIAGNOSTIC",
            "main/php.h:7:10: fatal error: 'stdlib.h' file not found",
        ),
        &[TOOLS],
    );
    #[cfg(target_os = "linux")]
    failure(
        cmd.env(
            "DIAGNOSTIC",
            "fatal error: zlib.h: No such file or directory",
        ),
        &["zlib1g-dev"],
    );
    let output = cmd
        .env("DIAGNOSTIC", "ld: duplicate symbol")
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(1));
    let error = String::from_utf8(output.stderr).unwrap();
    assert!(
        error.contains("duplicate symbol") && !error.contains("Hint:"),
        "{error}"
    );
}

#[test]
fn loader_errors_are_distinct_from_missing_link_inputs() {
    let dir = tempfile::tempdir().unwrap();
    tool(dir.path(), "php", r#"echo "$DIAGNOSTIC" >&2; exit 127"#);
    for error in [
        "php: error while loading shared libraries: libonig.so.5: cannot open shared object file",
        "dyld: Library not loaded: /usr/lib/libxml2.2.dylib",
    ] {
        failure(
            doctor(dir.path()).env("DIAGNOSTIC", error),
            &[error, "runtime library"],
        );
    }
}

#[test]
fn rejected_php_module_identifies_the_abi_mismatch() {
    let dir = tempfile::tempdir().unwrap();
    tool(
        dir.path(),
        "php",
        r#"
case "$*" in
    *extension_loaded*)
        echo 'Module compiled with module API=20230831' >&2
        echo 'PHP    compiled with module API=20240924' >&2
        exit 1 ;;
esac
PATH="$REAL_PATH" exec php "$@"
"#,
    );
    failure(
        &mut doctor(dir.path()),
        &[
            "PHP could not load native.so",
            "20230831",
            "20240924",
            "PHP ABI mismatch",
            "same NTS build",
        ],
    );
}

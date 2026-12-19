//! Exercise the real CLI with a private fixture. A correct answer alone can
//! come from Zend, so require a native trace from each execution as well.
use crate::Result;
use std::env;
use std::fs;
use std::process::{Command, Output};

const SCRIPT: &str = r#"<?php
declare(strict_types=1);
function total(int $n): int {
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) {
        $sum += 3 * ($i & 255);
    }
    return $sum;
}
echo total(4);
"#;

const PHP_INFO: &str = r#"
$php = PHP_VERSION . (PHP_ZTS ? " ZTS" : " NTS") . " (" . PHP_BINARY . ")";
if (PHP_ZTS || PHP_VERSION_ID < 80300 || PHP_VERSION_ID >= 80500) {
    fwrite(STDERR, "PHP $php is unsupported. Use PHP 8.3 or 8.4 NTS or install the phpc SDK.");
    exit(1);
}
if (!class_exists(PhpToken::class)) {
    fwrite(STDERR, "PHP $php has no tokenizer under php -n. Use the phpc SDK or a CLI with a built-in tokenizer.");
    exit(1);
}
echo $php;
"#;

fn checked(output: Output) -> Result<Output> {
    if !output.status.success() {
        let error = String::from_utf8_lossy(&output.stderr);
        let message = error.trim().trim_start_matches("phpc: ");
        return Err(format!("{message} ({})", output.status).into());
    }
    Ok(output)
}

fn native(cmd: &mut Command) -> Result<()> {
    let output = checked(cmd.env("PHPC_TRACE", "1").output()?)?;
    if output.stdout != b"18"
        || !String::from_utf8_lossy(&output.stderr)
            .lines()
            .any(|line| line == "phpc_native_0 native")
    {
        return Err("expected 18 and a native trace from the test script".into());
    }
    Ok(())
}

pub fn run() -> Result<()> {
    let php = Command::new("php")
        .args(["-n", "-r", PHP_INFO])
        .output()
        .map_err(|e| {
            format!("cannot run php: {e}. Install the phpc SDK or use the Docker trial")
        })?;
    let php = checked(php)?;
    println!(
        "OK  PHP {} with tokenizer",
        String::from_utf8_lossy(&php.stdout)
    );

    let compiler = env::current_exe()?;
    let mut scratch = tempfile::Builder::new();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        scratch.permissions(fs::Permissions::from_mode(0o700));
    }
    let dir = scratch.tempdir()?;
    let root = dir.path().canonicalize()?;
    let source = root.join("sum.php");
    fs::write(&source, SCRIPT)?;
    let phpc = |command: &str| {
        let mut cmd = Command::new(&compiler);
        cmd.env("TMPDIR", &root).arg(command).arg(&source);
        cmd
    };
    native(&mut phpc("run")).map_err(|e| format!("run failed: {e}"))?;
    println!("OK  phpc run");

    if env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        println!("SKIP  phpc compile (install the phpc SDK to build executables)");
        return Ok(());
    }

    let binary = root.join("sum");
    checked(phpc("compile").arg("-o").arg(&binary).output()?)
        .map_err(|e| format!("compile failed: {e}"))?;
    native(&mut Command::new(binary)).map_err(|e| format!("compiled executable failed: {e}"))?;
    println!("OK  phpc compile");
    Ok(())
}

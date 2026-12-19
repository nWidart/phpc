//! Exercise the real CLI with a private fixture. A correct answer alone can
//! come from Zend, so require a native trace from each execution as well.
use crate::Result;
use std::env;
use std::fs;
use std::path::Path;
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

// Diagnose the tools that actually ran. In particular, cc may use a private
// linker or sysroot, so looking for ld or headers on the host can mislead.
fn hint(message: &str) -> Option<&'static str> {
    // SDK verification can itself fail when the bundled PHP cannot start.
    if message.contains("error while loading shared libraries:")
        || message.contains("Library not loaded:")
    {
        return Some(
            "Install the named runtime library for this architecture and check the loader search path.",
        );
    }
    if message.starts_with("cannot open PHPC_EMBED_RUNTIME")
        || message.starts_with("check PHPC_EMBED_RUNTIME, missing embedded.version")
    {
        return Some(
            "Point PHPC_EMBED_RUNTIME at the runtime root or unset it and use the SDK's bin/phpc.",
        );
    }
    if message.starts_with("unsupported embedded PHP toolchain") {
        return Some(
            "Unset PHPC_EMBED_RUNTIME and use the complete SDK for this OS and architecture.",
        );
    }
    // phpc selects its own SDK, so the user may never have set the variable.
    if message.starts_with("invalid phpc SDK:") {
        return Some(
            "The SDK failed its integrity check. Reinstall the SDK and run its own phpc. See https://nwidart.github.io/phpc/getting-started/check/#reinstall-a-changed-sdk",
        );
    }
    if message.starts_with("php-config --includes failed") {
        return Some("Use the php-config from the same PHP installation or use the phpc SDK.");
    }
    if message.contains("Module compiled with module API=")
        || message.contains("Module compiled with build ID=")
    {
        return Some(
            "PHP ABI mismatch. Put php and php-config from the same NTS build first on PATH.",
        );
    }
    message.lines().find_map(tool_hint)
}

fn tool_hint(line: &str) -> Option<&'static str> {
    let tools = if cfg!(target_os = "macos") {
        "Install or select the Xcode Command Line Tools with the macOS SDK."
    } else {
        "On Debian 12, install build-essential and check that cc can find binutils."
    };
    if line.contains("cannot find -l") || line.contains("unable to find library -l") {
        return Some(
            "Install the missing development packages listed for Debian 12 in https://nwidart.github.io/phpc/getting-started/check/#repair-the-host-toolchain",
        );
    }
    if line.contains("library not found for -l")
        || (line.contains("ld: library '") && line.contains("' not found"))
        || line.contains("xcrun: error: invalid active developer path")
    {
        return Some(
            "Check the selected Xcode Command Line Tools and macOS SDK with xcrun --show-sdk-path.",
        );
    }
    if line.contains("cannot find 'ld'")
        || line.contains("cannot find ‘ld’")
        || line.contains("cannot execute 'ld'")
        || line.contains("cannot execute ‘ld’")
        || line.contains("ld: command not found")
        || line.contains("Executable \"ld\" doesn't exist")
        || line.contains("unable to find utility \"ld\"")
    {
        return Some(if cfg!(target_os = "macos") {
            "Missing linker. Check the Xcode Command Line Tools with xcrun --find ld."
        } else {
            "Missing linker. Install binutils on Debian 12 and check that cc can find ld."
        });
    }
    // Only classify the missing file, not the header that included it.
    if let Some((_, header)) = line
        .split_once("no include path in which to search for ")
        .or_else(|| {
            line.split_once("fatal error: ").filter(|(_, detail)| {
                detail.contains("file not found") || detail.contains("No such file or directory")
            })
        })
    {
        if ["php.h", "php_", "Zend/", "zend.h", "zend_", "TSRM/"]
            .iter()
            .any(|name| header.contains(name))
        {
            return Some(
                "Missing PHP headers. Check php-config --includes against the PHP CLI or use the phpc SDK.",
            );
        }
        if header.contains("zlib.h") && cfg!(target_os = "linux") {
            return Some("Install the zlib development headers (zlib1g-dev on Debian 12).");
        }
        if header.contains(".h") {
            return Some(tools);
        }
    }
    if line.contains("cannot run C compiler cc") {
        return Some(tools);
    }
    None
}

fn checked(output: Output) -> Result<Output> {
    if !output.status.success() {
        let error = String::from_utf8_lossy(&output.stderr);
        let message = error.trim().trim_start_matches("phpc: ");
        let mut failure = format!("{message} ({})", output.status);
        if let Some(advice) = hint(message) {
            failure.push_str("\nHint: ");
            failure.push_str(advice);
        }
        return Err(failure.into());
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

    let Some(runtime) = env::var_os("PHPC_EMBED_RUNTIME") else {
        println!(
            "SKIP  phpc compile (no SDK selected). Install the phpc SDK to build executables."
        );
        return Ok(());
    };

    let binary = root.join("sum");
    checked(phpc("compile").arg("-o").arg(&binary).output()?).map_err(|e| {
        format!(
            "compile failed: PHPC_EMBED_RUNTIME={}: {e}",
            Path::new(&runtime).display()
        )
    })?;
    native(&mut Command::new(binary)).map_err(|e| format!("compiled executable failed: {e}"))?;
    println!("OK  phpc compile");
    Ok(())
}

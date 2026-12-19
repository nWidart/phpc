#![cfg(target_os = "macos")]

use std::fs;
use std::os::unix::fs::{PermissionsExt, symlink};
use std::process::Command;

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

#[test]
fn moved_executable_needs_only_system_libraries_and_handles_cache_damage() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    let src = root.join("source");
    let scratch = root.join("temp files");
    let dest = root.join("moved");
    for path in [&src, &scratch, &dest] {
        fs::create_dir(path).unwrap();
    }
    fs::write(
        src.join("main.php"),
        r#"<?php
declare(strict_types=1);
function add(int $x, int $y): int {return $x+$y;}
function series(int $n): int {
    $sum = 0;
    for ($i = 1; $i <= $n; ++$i) { $sum = add($sum, $i); }
    return $sum;
}
function fees(array $items): int {
    $due = 0;
    foreach ($items as $item) {
        if ($item['cost'] >= 50) { $due += intdiv($item['cost'], 10); }
    }
    return $due;
}
require_once __DIR__ . '/math.php';
echo __FILE__, ' ', $argv[1], ' ', $argv[2], ' ', total(), PHP_EOL;
echo getcwd(), PHP_EOL;
try { add(PHP_INT_MAX, 1); } catch (TypeError $e) { echo $e->getMessage(), PHP_EOL; }
exit(23);
"#,
    )
    .unwrap();
    fs::write(
        src.join("math.php"),
        "<?php function total() { return add(series(8),fees([['cost'=>49],['cost'=>65]])); }",
    )
    .unwrap();

    let mut build = phpc();
    build
        .current_dir(&root)
        .args(["standalone", "source/main.php", "tool", "math.php"]);
    let result = build.output().unwrap();
    assert!(result.status.success(), "{result:?}");
    assert!(!build.output().unwrap().status.success());
    fs::remove_dir_all(&src).unwrap();
    let binary = dest.join("a renamed tool");
    fs::rename(root.join("tool"), &binary).unwrap();
    assert_eq!(fs::read_dir(&dest).unwrap().count(), 1);
    let verify = Command::new("/usr/bin/codesign")
        .arg("--verify")
        .arg(&binary)
        .output()
        .unwrap();
    assert!(verify.status.success(), "{verify:?}");

    let invoke = || {
        let mut cmd = Command::new("/usr/bin/sandbox-exec");
        cmd.args(["-p", r#"(version 1)(allow default)(deny file-read* (subpath "/opt/homebrew") (subpath "/usr/local"))"#]);
        let result = cmd
            .arg(&binary)
            .current_dir(&dest)
            .env_clear()
            .env("TMPDIR", &scratch)
            .env("PATH", "")
            .env("PHPC_TRACE", "1")
            .args(["--flag", "two words"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(23), "{result:?}");
        assert_eq!(
            String::from_utf8_lossy(&result.stdout),
            format!(
                "/__phpc__/main.php --flag two words 42\n{}\nadd(): Return value must be of type int, float returned\n",
                dest.display()
            )
        );
        assert_eq!(
            result.stderr,
            b"phpc_native_1 native\nphpc_native_2 native\nphpc_native_0 native\nphpc_native_0 fallback\n"
        );
    };
    invoke();
    invoke();
    let caches: Vec<_> = fs::read_dir(&scratch)
        .unwrap()
        .map(|f| f.unwrap().path())
        .filter(|p| p.extension().is_none())
        .collect();
    assert_eq!(caches.len(), 2);
    // The second launch verified both trees in full and sealed them.
    for cache in &caches {
        assert!(cache.with_extension("seal").is_file());
    }
    let cache = caches.iter().find(|p| p.join("php").is_file()).unwrap();
    assert!(cache.join("opcache.so").is_file());
    let native = caches
        .iter()
        .find(|p| p.join("native.so").is_file())
        .unwrap()
        .join("native.so");
    // Markers are just coordination hints. Never follow a symlink, hang
    // forever after a crashed publisher or remove someone else's marker.
    let native_dir = native.parent().unwrap();
    let marker = native_dir.with_extension("installing");
    fs::remove_dir_all(native_dir).unwrap();
    symlink(cache, &marker).unwrap();
    invoke();
    assert!(marker.is_symlink() && native.is_file());
    fs::remove_file(&marker).unwrap();
    fs::remove_dir_all(native_dir).unwrap();
    fs::create_dir(&marker).unwrap();
    fs::set_permissions(&marker, fs::Permissions::from_mode(0o700)).unwrap();
    let started = std::time::Instant::now();
    invoke();
    assert!(started.elapsed().as_secs() >= 3);
    assert!(marker.is_dir() && native.is_file());
    fs::remove_dir(&marker).unwrap();

    fs::write(&native, b"damaged").unwrap();
    invoke();
    assert_eq!(fs::read(native).unwrap(), b"damaged");

    // Never launch a modified interpreter or follow a replaced cache file.
    let php = cache.join("php");
    let len = fs::metadata(&php).unwrap().len();
    fs::remove_file(&php).unwrap();
    let damaged = fs::File::create_new(&php).unwrap();
    damaged.set_len(len).unwrap();
    damaged
        .set_permissions(fs::Permissions::from_mode(0o700))
        .unwrap();
    drop(damaged);
    invoke();
    fs::remove_file(&php).unwrap();
    symlink("/nonexistent", &php).unwrap();
    invoke();
    assert!(php.is_symlink());
    let names: Vec<_> = fs::read_dir(&scratch)
        .unwrap()
        .map(|f| f.unwrap().file_name().into_string().unwrap())
        .collect();
    assert_eq!(names.len(), 4, "{names:?}");
    assert_eq!(names.iter().filter(|n| n.ends_with(".seal")).count(), 2);
}

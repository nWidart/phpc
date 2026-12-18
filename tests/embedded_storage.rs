#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::fs;
use std::path::Path;
use std::process::{Command, Output};

fn build(app: &Path, flags: &[&str], out: &Path) -> Output {
    Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(app)
        .args(["standalone", "--embedded"])
        .args(flags)
        .arg("main.php")
        .arg(out)
        .output()
        .unwrap()
}

fn rejected(run: Output, out: &Path, error: &str) {
    assert!(!run.status.success() && !out.exists(), "{run:?}");
    assert!(
        String::from_utf8_lossy(&run.stderr).contains(error),
        "{run:?}"
    );
}

#[test]
fn rejects_malformed_traces_before_invoking_the_sdk() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let out = root.join("tool");
    let reject = |flags: &[&str], error| rejected(build(root, flags, &out), &out, error);
    reject(&["--raw-modules="], "requires a module trace file");
    reject(&["--raw-modules=missing"], "module trace missing");
    reject(&["--raw-modules=."], "regular file");
    reject(&["--raw-modules", "--raw-modules"], "once");
    reject(&["--auto-extensions", "--raw-modules"], "immediately after");
    let trace = root.join("trace");
    let flags = ["--raw-modules=trace"];
    fs::write(&trace, "").unwrap();
    reject(&flags, "empty module trace");
    fs::write(&trace, b"phpc_vm \xff\n").unwrap();
    reject(&flags, "UTF-8");
    for bad in [
        "",
        "phpc_native_0 native",
        "phpc_vm ",
        "phpc_vm  main.php",
        "phpc_vm ../main.php",
        "phpc_vm /main.php",
        "phpc_vm ./main.php",
        "phpc_vm a//b.php",
        "phpc_vm main.php extra",
        "phpc_vm main.php\0",
        &format!("phpc_vm {}.php", "a".repeat(1010)),
    ] {
        fs::write(&trace, format!("phpc_vm main.php\n{bad}\n")).unwrap();
        reject(&flags, "line 2");
    }
    fs::write(&trace, "phpc_vm main.php\n".repeat(100_001)).unwrap();
    reject(&flags, "100000 records");
    fs::File::create(&trace)
        .unwrap()
        .set_len(8 * 1024 * 1024 + 1)
        .unwrap();
    reject(&flags, "8 MiB");
}

#[test]
fn moved_storage_modes_match_php_for_traced_and_unseen_modules() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping embedded storage test: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let app = root.join("source");
    let dest = root.join("moved");
    fs::create_dir_all(app.join("config")).unwrap();
    fs::create_dir(app.join("lang")).unwrap();
    fs::create_dir(&dest).unwrap();
    fs::write(app.join("composer.json"), "{}").unwrap();
    let dump = Command::new("composer")
        .current_dir(&app)
        .env("COMPOSER_HOME", root.join("home"))
        .env("COMPOSER_DISABLE_NETWORK", "1")
        .env_remove("COMPOSER")
        .env_remove("COMPOSER_VENDOR_DIR")
        .args(["dump-autoload", "--no-plugins", "--no-scripts", "--no-dev"])
        .output()
        .unwrap();
    assert!(dump.status.success(), "{dump:?}");
    fs::write(app.join("lang/data.txt"), b"binary\0resource").unwrap();
    fs::write(
        app.join("main.php"),
        r#"<?php
// source-only-comment-71352
echo ini_get('precision'), file_get_contents(__DIR__.'/lang/data.txt');
echo require __DIR__.'/config/hot.php';
if ($argc > 1) {
    echo require __DIR__.'/config/cold.inc';
    fwrite(STDERR, "cold path\n");
    exit(23);
}
"#,
    )
    .unwrap();
    fs::write(
        app.join("config/hot.php"),
        "<?php return 'hot-literal-71352';",
    )
    .unwrap();
    fs::write(
        app.join("config/cold.inc"),
        "<?php return 'cold-literal-71352';",
    )
    .unwrap();
    let stock = [false, true].map(|cold| {
        Command::new("php")
            .current_dir(&app)
            .args(["-n", "-d", "precision=5", "main.php"])
            .args(cold.then_some("cold"))
            .output()
            .unwrap()
    });
    assert_eq!(stock[0].status.code(), Some(0));
    assert_eq!(stock[1].status.code(), Some(23));

    let trace = root.join("modules.trace");
    let option = format!("--raw-modules={}", trace.display());
    let out = root.join("tool");
    let compile = |flag: Option<&str>| {
        let mut flags: Vec<_> = flag.into_iter().collect();
        flags.extend(["--auto-extensions", "-d", "precision=5", "--composer"]);
        build(&app, &flags, &out)
    };
    for bad in ["missing.php", "lang/data.txt"] {
        fs::write(&trace, format!("phpc_vm main.php\nphpc_vm {bad}\n")).unwrap();
        rejected(
            compile(Some(&option)),
            &out,
            &format!("unknown module in trace: {bad}"),
        );
    }

    for (name, flag) in [
        ("default", None),
        ("selected", Some(option.as_str())),
        ("raw", Some("--raw-modules")),
    ] {
        let built = compile(flag);
        assert!(built.status.success(), "{built:?}");
        let bytes = fs::read(&out).unwrap();
        // These literals occur in the raw OPcache images. Output parity alone
        // would also pass if the builder ignored the storage option.
        let contains = |s: &str| bytes.windows(s.len()).any(|w| w == s.as_bytes());
        assert_eq!(contains("hot-literal-71352"), name != "default");
        assert_eq!(contains("cold-literal-71352"), name == "raw");
        assert!(!contains("source-only-comment-71352"));
        if name == "default" {
            let train = Command::new(&out)
                .env_clear()
                .env("PHPC_VM_TRACE", "1")
                .output()
                .unwrap();
            assert!(train.status.success(), "{train:?}");
            assert_eq!(train.stdout, stock[0].stdout);
            assert_eq!(train.stderr, b"phpc_vm main.php\nphpc_vm config/hot.php\n");
            fs::write(&trace, train.stderr.repeat(2)).unwrap();
        }
        fs::rename(&out, dest.join(name)).unwrap();
    }
    fs::remove_dir_all(&app).unwrap();
    fs::remove_file(trace).unwrap();
    for name in ["default", "selected", "raw"] {
        for (i, expected) in stock.iter().enumerate() {
            let run = Command::new(dest.join(name))
                .current_dir(&dest)
                .env_clear()
                .args((i == 1).then_some("cold"))
                .output()
                .unwrap();
            assert_eq!(run.status, expected.status, "{name}: {run:?}");
            assert_eq!(run.stdout, expected.stdout, "{name}");
            assert_eq!(run.stderr, expected.stderr, "{name}");
        }
    }
}

#[test]
fn damaged_raw_entry_fails_checksum_before_execution() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping raw checksum test: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let entry = root.join("main.php");
    let out = root.join("tool");
    fs::write(
        &entry,
        r#"<?php
if (@file_get_contents(__FILE__) !== false) exit(1);
echo 'raw-entry-sentinel-71352';
"#,
    )
    .unwrap();
    let built = build(root, &["--raw-modules"], &out);
    assert!(built.status.success(), "{built:?}");
    fs::remove_file(entry).unwrap();
    let run = Command::new(&out).env_clear().output().unwrap();
    let literal = b"raw-entry-sentinel-71352";
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, literal);
    let mut bytes = fs::read(&out).unwrap();
    let offset = bytes
        .windows(literal.len())
        .position(|w| w == literal)
        .unwrap();
    bytes[offset] ^= 1;
    fs::write(&out, bytes).unwrap();
    #[cfg(target_os = "macos")]
    {
        let sign = Command::new("codesign")
            .args(["--force", "-s", "-"])
            .arg(&out)
            .output()
            .unwrap();
        assert!(sign.status.success(), "{sign:?}");
    }
    let run = Command::new(out).env_clear().output().unwrap();
    assert_eq!(run.status.code(), Some(255), "{run:?}");
    let errors = [run.stdout, run.stderr].concat();
    assert!(String::from_utf8_lossy(&errors).contains("phpc: invalid embedded VM checksum"));
}

#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::fs;
use std::path::Path;
use std::process::{Command, Output};

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

fn compiler(root: &Path) -> Command {
    let mut cmd = phpc();
    cmd.current_dir(root);
    cmd
}

fn rejected(run: Output, out: &Path, error: &str) {
    assert!(!run.status.success(), "{run:?}");
    assert!(!out.exists(), "published {}", out.display());
    assert!(
        String::from_utf8_lossy(&run.stderr).contains(error),
        "{run:?}"
    );
}

#[test]
fn validates_budget_options_before_sdk_lookup() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let limit = "--binary-budget=12345678";
    fs::write(root.join("hits.trace"), "phpc_vm main.php\n").unwrap();
    for (mode, files) in [
        (["standalone", "--embedded"], &["main.php", "tool"][..]),
        (["build", "--web"], &["main.php", "-o", "tool"][..]),
    ] {
        let valid = compiler(root)
            .env_remove("PHPC_EMBED_RUNTIME")
            .args(mode)
            .args([limit, "--raw-modules=hits.trace", "--auto-extensions"])
            .args(files)
            .output()
            .unwrap();
        rejected(valid, &root.join("tool"), "set PHPC_EMBED_RUNTIME");
        for flags in [
            vec!["--binary-budget"],
            vec!["--binary-budget="],
            vec!["--binary-budget=0"],
            vec!["--binary-budget=-1"],
            vec!["--binary-budget=1.5"],
            vec!["--binary-budget=18446744073709551616"],
            vec![limit, limit],
            vec!["--auto-extensions", limit],
            vec![limit, "--raw-modules"],
            vec!["--raw-modules", limit],
        ] {
            let run = compiler(root)
                .env_remove("PHPC_EMBED_RUNTIME")
                .args(mode)
                .args(flags)
                .args(files)
                .output()
                .unwrap();
            rejected(run, &root.join("tool"), "budget");
        }
    }
}

#[test]
fn selection_uses_trace_frequency_and_preserves_every_module_after_relocation() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping module selection: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let app = root.join("source");
    let moved = root.join("moved");
    fs::create_dir(&app).unwrap();
    fs::create_dir(&moved).unwrap();
    fs::write(
        app.join("main.php"),
        r#"<?php
declare(strict_types=1);
function add(int $x, int $y): int { return $x + $y; }
$data = require __DIR__ . '/' . $argv[1];
echo substr($data, 0, 20), " ", strlen($data), " ", add(40, 2), "\n";
try { add(PHP_INT_MAX, 1); }
catch (TypeError $e) { echo $e->getMessage(), "\n"; }
"#,
    )
    .unwrap();
    // Equal-sized choices in lexical order. The unobserved one is small
    // enough to fit alongside either, but must stay compressed with a trace.
    let modules = ["a.php", "z.php", "unseen.php"];
    let markers = [
        "rare-module-e4b06e08",
        "warm-module-e4b06e08",
        "cold-module-e4b06e08",
    ];
    for ((name, marker), len) in modules.into_iter().zip(markers).zip([384, 384, 8]) {
        let data = "Q".repeat(len * 1024);
        fs::write(app.join(name), format!("<?php return '{marker}{data}';")).unwrap();
    }
    let stock = modules.map(|name| {
        let run = Command::new("php")
            .current_dir(&app)
            .args(["-n", "main.php", name])
            .output()
            .unwrap();
        assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
        run.stdout
    });
    let out = root.join("tool");
    let build = |flags: &[&str]| {
        compiler(&app)
            .args(["standalone", "--embedded"])
            .args(flags)
            .args(["--auto-extensions", "main.php"])
            .arg(&out)
            .args(modules)
            .output()
            .unwrap()
    };
    let baseline = build(&[]);
    assert!(baseline.status.success(), "{baseline:?}");
    let size = out.metadata().unwrap().len();
    fs::remove_file(&out).unwrap();
    // Account for linker padding and signatures, with room for one large image.
    let limit = size + 544 * 1024;
    let budget = format!("--binary-budget={limit}");
    let trace = "--raw-modules=hits.trace";
    rejected(build(&["--binary-budget=1"]), &out, "budget");
    fs::write(app.join("hits.trace"), "phpc_vm missing.php\n").unwrap();
    rejected(build(&[&budget, trace]), &out, "unknown module in trace");

    let hits = "phpc_vm a.php\n".to_owned() + &"phpc_vm z.php\n".repeat(32);
    fs::write(app.join("hits.trace"), hits).unwrap();
    let generous = size + 2 * 1024 * 1024;
    let all = format!("--binary-budget={generous}");
    for (name, cap, flags, raw) in [
        (
            "popular",
            limit,
            vec![budget.as_str(), trace],
            [false, true, false],
        ),
        ("automatic", generous, vec![all.as_str()], [true; 3]),
    ] {
        let built = build(&flags);
        assert!(built.status.success(), "{built:?}");
        let bytes = fs::read(&out).unwrap();
        assert!(bytes.len() as u64 <= cap);
        for (marker, expected) in markers.iter().zip(raw) {
            assert_eq!(
                bytes.windows(marker.len()).any(|w| w == marker.as_bytes()),
                expected,
                "{name}: {marker}"
            );
        }
        fs::rename(&out, moved.join(name)).unwrap();
    }
    fs::write(&out, b"preserve").unwrap();
    assert!(!build(&[&budget, trace]).status.success());
    assert_eq!(fs::read(&out).unwrap(), b"preserve");
    fs::remove_dir_all(&app).unwrap();
    for tool in ["popular", "automatic"] {
        for (module, expected) in modules.iter().zip(&stock) {
            let run = Command::new(moved.join(tool))
                .current_dir(&moved)
                .env_clear()
                .env("PHPC_TRACE", "1")
                .arg(module)
                .output()
                .unwrap();
            assert!(run.status.success(), "{run:?}");
            assert_eq!(&run.stdout, expected, "{tool}: {module}");
            assert_eq!(
                run.stderr,
                b"phpc_native_0 native\nphpc_native_0 fallback\n"
            );
        }
    }
}

#[test]
fn web_budget_includes_the_server_and_public_assets() {
    let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping web budget: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    if std::env::var_os("PHPC_SERVER_LIB").is_none()
        && !Path::new(&runtime).join("libphpc_server_v1.a").is_file()
    {
        eprintln!("skipping web budget: no server library");
        return;
    }
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let site = root.join("site");
    fs::write(root.join("index.php"), "<?php echo 'web-budget-ed8e2f80';").unwrap();
    let build = |limit: u64| {
        compiler(root)
            .args(["build", "--web"])
            .arg(format!("--binary-budget={limit}"))
            .args(["--auto-extensions", "index.php", "-o", "site"])
            .output()
            .unwrap()
    };
    let result = build(1 << 30);
    assert!(result.status.success(), "{result:?}");
    let size = site.metadata().unwrap().len();
    fs::remove_file(&site).unwrap();
    fs::write(root.join("theme.css"), vec![b' '; 512 * 1024]).unwrap();
    rejected(build(size + 128 * 1024), &site, "budget");
}

use std::fs;
use std::io::{self, Write};
use std::path::Path;
use std::process::Command;

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

#[test]
fn composer_psr4_weak_calls_into_strict_entry() {
    let dir = tempfile::tempdir().unwrap();
    let app = dir.path().join("app");
    let cwd = dir.path().join("caller");
    fs::create_dir_all(app.join("src")).unwrap();
    fs::create_dir(&cwd).unwrap();
    for file in ["composer.json", "main.php", "src/Calculator.php"] {
        fs::copy(Path::new("examples/composer").join(file), app.join(file)).unwrap();
    }

    let mut composer = Command::new("composer");
    let output = composer
        .current_dir(&app)
        .env("COMPOSER_HOME", dir.path().join("home"))
        .env("COMPOSER_DISABLE_NETWORK", "1")
        .env_remove("COMPOSER")
        .env_remove("COMPOSER_VENDOR_DIR")
        .args([
            "dump-autoload",
            "--no-interaction",
            "--no-plugins",
            "--no-scripts",
            "--no-dev",
        ])
        .output();
    let output = match output {
        Err(e) if e.kind() == io::ErrorKind::NotFound => {
            // Keep the skip visible even under the default test output capture.
            writeln!(
                io::stderr(),
                "Skipping PSR-4 test. Install Composer 2 on PATH and rerun `cargo test --test composer`."
            )
            .unwrap();
            return;
        }
        result => result.expect("failed to launch Composer"),
    };
    assert!(output.status.success(), "{output:?}");

    let entry = "../app/main.php";
    let baseline = Command::new("php")
        .current_dir(&cwd)
        .args(["-n", entry])
        .output()
        .unwrap();
    assert!(baseline.status.success(), "{baseline:?}");
    assert!(baseline.stderr.is_empty(), "{baseline:?}");
    let stdout = String::from_utf8(baseline.stdout).unwrap();
    let app = app.canonicalize().unwrap();
    assert!(stdout.starts_with("Weak caller: 42\n"));
    assert!(stdout.contains(&format!("add in {}/main.php:", app.display())));
    assert!(stdout.contains(&format!(
        "Demo\\Calculator in {}/src/Calculator.php:",
        app.display()
    )));
    assert!(stdout.contains("Strict caller: add(): Argument #1"));
    assert!(stdout.contains("Invalid input: add(): Argument #1"));
    let (_, overflow) = stdout.split_once("Overflow: add(): Return value").unwrap();
    assert!(overflow.contains("Demo\\Calculator::sum("));

    let result = phpc()
        .current_dir(&cwd)
        .env("PHPC_TRACE", "1")
        .args(["run", entry])
        .output()
        .unwrap();
    assert_eq!(result.status, baseline.status, "{result:?}");
    assert_eq!(String::from_utf8(result.stdout).unwrap(), stdout);
    assert_eq!(
        String::from_utf8_lossy(&result.stderr),
        "phpc_native_0 native\nphpc_native_0 fallback\n"
    );

    // A bare dump-autoload can map Composer's own InstalledVersions class
    // without generating the corresponding file. Report it without blocking
    // dependency-free projects.
    let discovery = phpc()
        .current_dir(&cwd)
        .args(["discover", entry])
        .output()
        .unwrap();
    assert!(discovery.status.success(), "{discovery:?}");
    let manifest: serde_json::Value = serde_json::from_slice(&discovery.stdout).unwrap();
    assert!(
        manifest["files"]
            .as_array()
            .unwrap()
            .iter()
            .any(|f| f == "src/Calculator.php")
    );
    assert!(manifest["packages"].as_array().unwrap().is_empty());

    // Class maps resolve without stat() on the virtual files.
    let generated = composer.arg("--classmap-authoritative").output().unwrap();
    assert!(generated.status.success(), "{generated:?}");
    let packed = phpc()
        .current_dir(&cwd)
        .args([
            "pack",
            entry,
            "app.vm",
            "src/Calculator.php",
            "vendor/autoload.php",
            "vendor/composer/ClassLoader.php",
            "vendor/composer/autoload_real.php",
            "vendor/composer/autoload_static.php",
        ])
        .output()
        .unwrap();
    assert!(packed.status.success(), "{packed:?}");
    fs::remove_dir_all(&app).unwrap();
    let vm = phpc()
        .current_dir(&cwd)
        .env("PHPC_TRACE", "1")
        .args(["exec", "app.vm"])
        .output()
        .unwrap();
    assert!(vm.status.success(), "{vm:?}");
    assert_eq!(vm.stderr, result.stderr);
    let actual = String::from_utf8(vm.stdout).unwrap();
    assert_eq!(actual, stdout.replace(app.to_str().unwrap(), "/__phpc__"));
}

#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::fs;
use std::os::unix::fs::symlink;
use std::path::Path;
use std::process::Command;

fn write(root: &Path, file: &str, data: &str) {
    let path = root.join(file);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, data).unwrap();
}

fn failure(cmd: &mut Command, args: &[&str], expected: &str) {
    let result = cmd.args(args).output().unwrap();
    assert!(
        !result.status.success() && result.stdout.is_empty(),
        "{result:?}"
    );
    let message = String::from_utf8_lossy(&result.stderr);
    assert!(message.contains(expected), "{message}");
    assert!(!message.contains("secret-value"));
}

#[test]
fn discovery_and_flags_fail_before_toolchain_or_build() {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path();
    write(root, "composer.json", "{}");
    write(root, "sub/file", "");
    let command = || {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
        cmd.current_dir(root.join("sub"))
            .env_remove("PHPC_EMBED_RUNTIME")
            .arg("serve");
        cmd
    };
    failure(&mut command(), &[], "public/index.php");
    write(root, "public/index.php", "<?php");
    write(root, "index.php", "<?php");
    failure(&mut command(), &[], "both public/index.php and index.php");
    failure(
        &mut command(),
        &["--entry", "public/index.php"],
        "PHPC_EMBED_RUNTIME",
    );
    failure(
        &mut command(),
        &["--public-root", "public"],
        "PHPC_EMBED_RUNTIME",
    );
    failure(
        &mut command(),
        &["--entry", "public/index.php", "--public-root", ".."],
        "inside the Composer project",
    );
    failure(&mut command(), &["--port", "65536"], "65535");
    failure(&mut command(), &["--workers", "0"], "1 to 64");
    failure(&mut command(), &["-d", "password=secret-value"], "numeric");
    failure(&mut command(), &["--entry", "--workers"], "phpc serve");
    assert!(command().arg("--help").status().unwrap().success());
}

#[test]
fn passive_checks_cover_both_install_modes_without_running_the_app() {
    // Just enough of a private install to reach the passive checks in CI.
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().join("app");
    let sdk = temp.path().join("sdk");
    let platform = if cfg!(target_os = "macos") {
        "darwin"
    } else {
        "linux"
    };
    write(
        &sdk,
        "embedded.version",
        &format!("phpc-8.4.29-{platform}-{}-v2", std::env::consts::ARCH),
    );
    for name in [
        "bin/php-config",
        "libphpc.a",
        "libphpc_server_v1.a",
        "modules.tsv",
    ] {
        write(&sdk, name, "");
    }
    let php = Command::new("php")
        .args(["-n", "-r", "echo PHP_BINARY;"])
        .output()
        .unwrap();
    symlink(String::from_utf8(php.stdout).unwrap(), sdk.join("bin/php")).unwrap();
    let command = || {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
        cmd.current_dir(&root)
            .arg("serve")
            .env("PHPC_EMBED_RUNTIME", &sdk)
            .env_remove("PHPC_SERVER_LIB")
            .env_remove("APP_KEY")
            .env("XDG_CACHE_HOME", temp.path().join("cache"));
        cmd
    };
    let poison = "<?php file_put_contents('executed','unsafe');";
    write(&root, "public/index.php", poison);
    write(
        &root,
        "composer.json",
        r#"{"require":{"example/missing":"*"}}"#,
    );
    failure(&mut command(), &[], "composer install");
    for name in [
        "autoload.php",
        "composer/ClassLoader.php",
        "composer/autoload_static.php",
        "composer/autoload_real.php",
    ] {
        write(&root, &format!("vendor/{name}"), poison);
    }
    failure(&mut command(), &[], "requires example/missing");
    write(
        &root,
        "composer.json",
        r#"{"require-dev":{"example/dev":"*"}}"#,
    );
    let installed = "vendor/composer/installed.json";
    write(&root, installed, r#"{"packages":[],"dev":true}"#);
    failure(&mut command(), &[], "requires example/dev");
    write(&root, installed, r#"{"packages":[],"dev":false}"#);
    failure(&mut command(), &[], "composer dump-autoload");
    for name in [
        "autoload_classmap.php",
        "autoload_psr4.php",
        "autoload_namespaces.php",
    ] {
        write(&root, &format!("vendor/composer/{name}"), poison);
    }
    write(
        &root,
        "composer.json",
        r#"{"require":{"ext-phpc-missing":"*"}}"#,
    );
    failure(&mut command(), &[], "ext-phpc-missing");
    write(
        &root,
        "composer.json",
        r#"{"config":{"http-basic":{"example":"secret-value"}}}"#,
    );
    failure(&mut command(), &[], "credentials");
    write(
        &root,
        "composer.json",
        r#"{"repositories":[{"url":"https://user:secret-value@example.org"}]}"#,
    );
    failure(&mut command(), &[], "credentials");
    write(&root, "composer.json", "{}");
    write(
        &root,
        installed,
        r#"{"packages":[{"name":"laravel/framework"}]}"#,
    );
    write(&root, "vendor/laravel/framework/test.php", poison);
    failure(&mut command(), &[], "--trust-laravel");
    failure(&mut command(), &["--trust-laravel"], "APP_KEY");
    failure(
        command()
            .env("APP_KEY", "secret-value")
            .env("PHPC_STATE_DIR", root.join("public/state")),
        &["--trust-laravel"],
        "PHPC_STATE_DIR",
    );
    failure(
        command().env("XDG_CACHE_HOME", root.join("public/cache")),
        &[],
        "XDG_CACHE_HOME",
    );
    assert!(!root.join("public/cache").exists());
    assert!(!root.join("executed").exists());
}

#[test]
fn compiled_preview_lifecycle() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none()
        || std::env::var_os("PHPC_SERVER_LIB").is_none()
    {
        return;
    }
    assert!(
        Command::new("python3")
            .args(["tests/fixtures/web/serve.py", env!("CARGO_BIN_EXE_phpc")])
            .status()
            .unwrap()
            .success()
    );
}

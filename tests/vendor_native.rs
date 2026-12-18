use std::fs;
use std::path::Path;
use std::process::{Command, Output};

const BOTH: &str = "acme/one,acme/two";
const TRACE: &str =
    "phpc_native_0 native\nphpc_native_1 native\nphpc_native_2 native\nphpc_native_2 fallback\n";

fn ok(cmd: &mut Command) -> Output {
    let result = cmd.output().unwrap();
    assert!(result.status.success(), "{cmd:?}: {result:?}");
    result
}

fn write(root: &Path, file: &str, data: &str) {
    let path = root.join(file);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, data).unwrap();
}

// Let Composer generate the installed metadata and loader. The direct dependency
// has eager code, its dependency is lazy, and a sibling shares a name prefix.
fn fixture(root: &Path) {
    write(
        root,
        "composer.json",
        r#"{
            "name":"demo/shop",
            "repositories":[
                {"packagist.org":false},
                {"type":"path","url":"packages/*","options":{"symlink":false}}
            ],
            "require":{"acme/one":"1.0.0","acme/two-old":"1.0.0"}
        }"#,
    );
    write(
        root,
        "packages/one/composer.json",
        r#"{"name":"acme/one","version":"1.0.0","require":{"acme/two":"1.0.0"},
            "autoload":{"files":["boot.php"]}}"#,
    );
    write(
        root,
        "packages/one/boot.php",
        r#"<?php declare(strict_types=1);
namespace One;
function subtotal(array $prices): int {
    $sum = 0;
    foreach ($prices as $price) { $sum += $price; }
    return $sum;
}
"#,
    );
    for (package, namespace) in [("two", "Two"), ("two-old", "Legacy")] {
        let path = root.join("packages").join(package);
        let meta = serde_json::json!({
            "name": format!("acme/{package}"),
            "version": "1.0.0",
            "autoload": {"psr-4": {format!("{namespace}\\"): "src/"}}
        });
        write(&path, "composer.json", &meta.to_string());
        write(
            &path,
            "src/Bill.php",
            &r#"<?php declare(strict_types=1);
namespace PACKAGE;
final class Bill {
    public static function bump(int $x): int { return $x + 1; }
    public static function total(int $unit, int $n): int {
        $sum = 0;
        for ($i = 0; $i < $n; ++$i) { $sum += $unit; }
        return $sum;
    }
}
"#
            .replace("PACKAGE", namespace),
        );
    }
    write(
        root,
        "main.php",
        r#"<?php declare(strict_types=1);
require __DIR__.'/vendor/autoload.php';
function bump(int $x): int { return $x + 1; }
if (class_exists(Two\Bill::class, false)) throw new Exception('eager load');
echo bump(1), ' ', One\subtotal([3, 4]), ' ', Two\Bill::bump(5), ' ',
     Two\Bill::total(7, 6), ' ', Legacy\Bill::total(5, 3), "\n";
try { Two\Bill::total(PHP_INT_MAX, 2); }
catch (TypeError $e) {
    echo $e->getMessage(), "\n", basename($e->getFile()), ':', $e->getLine(), "\n";
}
"#,
    );
    ok(Command::new("composer")
        .current_dir(root)
        .env("COMPOSER_HOME", root.join("home"))
        .env("COMPOSER_DISABLE_NETWORK", "1")
        .env_remove("COMPOSER")
        .env_remove("COMPOSER_VENDOR_DIR")
        .args([
            "install",
            "--no-dev",
            "--no-interaction",
            "--no-plugins",
            "--no-scripts",
        ]));
    fs::remove_dir_all(root.join("packages")).unwrap();
}

fn stock(root: &Path) -> Vec<u8> {
    let run = ok(Command::new("php")
        .current_dir(root)
        .args(["-n", "main.php"]));
    assert!(run.stderr.is_empty(), "{run:?}");
    assert_eq!(
        run.stdout,
        b"2 7 6 42 15\nTwo\\Bill::total(): Return value must be of type int, float returned\nBill.php:8\n"
    );
    run.stdout
}

fn compiler(root: &Path, packages: Option<&str>) -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.current_dir(root)
        .env_remove("PHPC_COST_MODEL")
        .env_remove("PHPC_NATIVE_VENDOR");
    if let Some(value) = packages {
        cmd.env("PHPC_NATIVE_VENDOR", value);
    }
    cmd
}

#[test]
fn offline_packages_run_with_stock_php() {
    let dir = tempfile::tempdir().unwrap();
    fixture(dir.path());
    stock(dir.path());
}

#[test]
fn package_selection_preserves_php_and_costs_only_vendor_entries() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let expected = stock(root);
    for (out, packages, trace) in [
        ("default", None, "phpc_native_0 native\n"),
        (
            "transitive",
            Some("acme/two"),
            "phpc_native_0 native\nphpc_native_1 native\nphpc_native_1 fallback\n",
        ),
        ("both", Some(BOTH), TRACE),
    ] {
        ok(compiler(root, packages).args(["build", "--composer", "main.php", out]));
        let dest = root.join(out);
        for file in [
            "vendor/autoload.php",
            "vendor/composer/ClassLoader.php",
            "vendor/acme/two-old/src/Bill.php",
            "vendor/acme/one/boot.php",
            "vendor/acme/two/src/Bill.php",
        ] {
            let selected = match file {
                "vendor/acme/one/boot.php" => packages == Some(BOTH),
                "vendor/acme/two/src/Bill.php" => packages.is_some(),
                _ => false,
            };
            let staged = fs::read_to_string(dest.join("app").join(file)).unwrap();
            if selected {
                assert_eq!(staged.matches("phpc_native_").count(), 1, "{out} {file}");
            } else {
                assert_eq!(
                    staged,
                    fs::read_to_string(root.join(file)).unwrap(),
                    "{out} {file}"
                );
            }
        }
        let run = ok(Command::new("php")
            .current_dir(dest)
            .env("PHPC_TRACE", "1")
            .args(["-n", "-d", "extension=./native.so", "app/main.php"]));
        assert_eq!(run.stdout, expected, "{out}");
        assert_eq!(run.stderr, trace.as_bytes(), "{out}");
    }
}

#[test]
fn invalid_package_selections_fail_without_publishing_a_program() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    for (i, names) in [
        "",
        "acme",
        "acme/*",
        "acme/../two",
        "acme/missing",
        "acme/two,",
        "acme/one,acme/one",
        "acme/one,acme/missing",
    ]
    .iter()
    .enumerate()
    {
        let out = format!("invalid-{i}");
        let result = compiler(root, Some(names))
            .args(["build", "--composer", "main.php", &out])
            .output()
            .unwrap();
        assert!(!result.status.success(), "{names:?}: {result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("PHPC_NATIVE_VENDOR"),
            "{names:?}: {result:?}"
        );
        assert!(!root.join(&out).join("app/main.php").exists());
        assert!(!root.join(&out).join("native.so").exists());
    }
}

#[cfg(any(target_os = "linux", target_os = "macos"))]
#[test]
fn embedded_vendor_loops_survive_removing_the_installation() {
    let Some(sdk) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping embedded vendor test: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().join("original");
    fixture(&root);
    let expected = stock(&root);
    ok(compiler(&root, Some(BOTH))
        .env(
            "PHPC_EMBED_RUNTIME",
            Path::new(&sdk).canonicalize().unwrap(),
        )
        .args(["standalone", "--embedded", "--composer", "main.php", "tool"]));
    let binary = dir.path().join("moved tool");
    fs::rename(root.join("tool"), &binary).unwrap();
    fs::remove_dir_all(root).unwrap();
    let run = ok(Command::new(binary)
        .current_dir(dir.path())
        .env_clear()
        .env("PATH", "")
        .env("PHPC_TRACE", "1"));
    assert_eq!(run.stdout, expected);
    assert_eq!(run.stderr, TRACE.as_bytes());
}

#[test]
fn discovery_limits_analysis_to_selected_package_code() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let package = root.join("vendor/acme/two");
    let loop_code = fs::read_to_string(package.join("src/Bill.php")).unwrap();
    write(&package, "view.blade.php", &loop_code);
    write(&package, "vendor/other/dependency/nested.php", &loop_code);
    write(
        &package,
        "weak.php",
        &loop_code.replace("strict_types=1", "strict_types=0"),
    );
    write(
        &package,
        "future.php",
        "<?php declare(strict_types=1); function bad( {",
    );
    fs::write(
        package.join("bytes.php"),
        b"<?php declare(strict_types=1); // \xff",
    )
    .unwrap();
    let selected = Some("acme/two,acme/one");
    let discovery = ok(compiler(root, selected).args(["discover", "main.php"]));
    let plan: serde_json::Value = serde_json::from_slice(&discovery.stdout).unwrap();
    assert_eq!(
        plan["native_packages"],
        serde_json::json!(["acme/one", "acme/two"])
    );
    let out = ok(compiler(root, selected).args(["build", "--composer", "main.php", "out"]));
    assert!(
        String::from_utf8_lossy(&out.stdout).contains("3 native functions"),
        "{out:?}"
    );
    for file in [
        "view.blade.php",
        "vendor/other/dependency/nested.php",
        "weak.php",
        "future.php",
        "bytes.php",
    ] {
        assert_eq!(
            fs::read(package.join(file)).unwrap(),
            fs::read(root.join("out/app/vendor/acme/two").join(file)).unwrap(),
            "{file}"
        );
    }
}

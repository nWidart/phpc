#![cfg(any(target_os = "macos", target_os = "linux"))]

use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::process::{Command, Output};

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

fn write(app: &Path, file: &str, source: &str) {
    let path = app.join(file);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, source).unwrap();
}

fn fixture(root: &Path) {
    let app = root.join("original");
    write(
        &app,
        "composer.json",
        r#"{
            "name": "example/receipt",
            "autoload": {
                "psr-4": {"Shop\\": "src/"},
                "files": ["helpers.php"]
            }
        }"#,
    );
    write(
        &app,
        "helpers.php",
        r#"<?php
declare(strict_types=1);
function quantity() { return nextQuantity(6); }
function nextQuantity(int $n): int { return $n + 1; }
function sumOrder(array $numbers): int {
    $sum = 0;
    foreach ($numbers as $number) {
        $sum += $number;
    }
    return $sum;
}
"#,
    );
    write(
        &app,
        "src/Pricing.php",
        r#"<?php
declare(strict_types=1);
namespace Shop;
final class Pricing {
    public function total(int $unit, int $count): int {
        return $unit * $count;
    }
}
"#,
    );
    write(
        &app,
        "config/order.php",
        r#"<?php
++$loads;
return [Shop\Pricing::class, 'total', 6];
"#,
    );
    write(&app, "lang/label.txt", "items");
    write(
        &app,
        "main.php",
        r#"<?php
$loader = require __DIR__ . '/vendor/autoload.php';
$loads = 0;
if (sumOrder([7=>2, 'last'=>3]) !== 5 || sumOrder([2, '3']) !== 5) {
    throw new Exception('Expected integer reduction and numeric string replay');
}
[$class, $method, $unit] = include __DIR__ . '/config/order.php';
require_once __DIR__ . '/config/order.php';
if (isset($loader->getClassMap()[$class]) || class_exists($class, false)) {
    throw new Exception('Expected lazy PSR-4 lookup');
}
$pricing = new $class();
$reflection = new ReflectionMethod($pricing, $method);
echo file_get_contents(__DIR__ . '/lang/label.txt'), ' ', $pricing->$method($unit, quantity()), PHP_EOL;
echo $reflection->getDeclaringClass()->getName(), '::', $reflection->getName(), ' ',
     $reflection->invoke($pricing, 5, 3), PHP_EOL;
try {
    nextQuantity(PHP_INT_MAX);
    throw new Exception('Expected overflow in original PHP body');
} catch (TypeError $error) {
    if ($error->getFile() !== __DIR__.'/helpers.php' || $error->getLine() !== 4) {
        throw $error;
    }
}
echo json_encode([
    $loads,
    $reflection->getFileName() === __DIR__ . '/src/Pricing.php',
    file_exists(__DIR__ . '/src/Pricing.php'),
    is_file(__DIR__ . '/config/order.php'),
    is_dir(__DIR__ . '/src'),
    file_exists(__DIR__ . '/src/Missing.php'),
    is_file(__DIR__ . '/src'),
    is_dir(__DIR__ . '/src/Pricing.php'),
]), PHP_EOL;
"#,
    );
    let dump = Command::new("composer")
        .current_dir(&app)
        .env("COMPOSER_HOME", root.join("home"))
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
        .output()
        .expect("install Composer 2 on PATH for the offline autoload fixture");
    assert!(dump.status.success(), "{dump:?}");
}

fn build(root: &Path) -> Output {
    phpc()
        .current_dir(root)
        .args([
            "standalone",
            "--composer-vm",
            "--no-source",
            "original/main.php",
            "tool",
        ])
        .output()
        .unwrap()
}

fn assert_no_source(dir: &Path) {
    for entry in fs::read_dir(dir).unwrap() {
        let entry = entry.unwrap();
        let path = entry.path();
        let kind = entry.file_type().unwrap();
        if kind.is_dir() {
            assert_no_source(&path);
        } else {
            assert!(kind.is_file(), "unexpected cache entry {path:?}");
            let data = fs::read(&path).unwrap();
            if path.extension().is_some_and(|ext| ext == "php") {
                assert!(data.is_empty(), "nonempty PHP placeholder {path:?}");
            }
            if let Ok(text) = std::str::from_utf8(&data) {
                assert!(!text.contains("<?php"), "PHP source in {path:?}");
            }
        }
    }
}

#[cfg(target_os = "macos")]
#[test]
fn moved_composer_vm_runs_without_readable_php() {
    check_moved(false);
}

#[cfg(target_os = "macos")]
#[test]
fn moved_source_free_project_loads_selected_shared_extension() {
    let inventory = phpc().arg("extensions").output().unwrap();
    assert!(inventory.status.success(), "{inventory:?}");
    let report: serde_json::Value = serde_json::from_slice(&inventory.stdout).unwrap();
    match report["modules"]["intl"]["kind"].as_str() {
        Some("shared") => (),
        Some("built-in" | "missing") => return,
        _ => panic!("{report}"),
    }

    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    fixture(&root);
    write(
        &root,
        "original/main.php",
        r#"<?php
require __DIR__ . '/vendor/autoload.php';
echo Normalizer::normalize("e\u{301}"), ' ', nextQuantity(41), PHP_EOL;
"#,
    );
    let build = phpc()
        .current_dir(&root)
        .args([
            "standalone",
            "--extensions",
            "intl",
            "--composer-vm",
            "--no-source",
            "original/main.php",
            "tool",
        ])
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    fs::remove_dir_all(root.join("original")).unwrap();
    let moved = root.join("moved tool");
    fs::rename(root.join("tool"), &moved).unwrap();
    let cache = tempfile::tempdir_in(&root).unwrap();
    for _ in 0..2 {
        let run = Command::new(&moved)
            .current_dir(&root)
            .env_clear()
            .env("TMPDIR", cache.path())
            .env("PATH", "")
            .env("PHPC_TRACE", "1")
            .env("PHPC_VM_TRACE", "1")
            .output()
            .unwrap();
        assert!(run.status.success(), "{run:?}");
        assert_eq!(run.stdout, "é 42\n".as_bytes());
        let trace = String::from_utf8(run.stderr).unwrap();
        assert!(
            trace.contains("phpc_vm helpers.php") && trace.contains(" native\n"),
            "{trace}"
        );
    }
    assert_no_source(cache.path());
}

#[test]
fn embedded_composer_vm_runs_with_no_cache() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping embedded Composer test: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    check_moved(true);
}

fn check_moved(embedded: bool) {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    fixture(&root);
    let stock = Command::new("php")
        .current_dir(&root)
        .args(["-n", "original/main.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    assert_eq!(
        String::from_utf8_lossy(&stock.stdout),
        "items 42\nShop\\Pricing::total 15\n[1,true,true,true,true,false,false,false]\n"
    );

    let built = if embedded {
        let runtime = Path::new(&std::env::var_os("PHPC_EMBED_RUNTIME").unwrap())
            .canonicalize()
            .unwrap();
        phpc()
            .env("PHPC_EMBED_RUNTIME", runtime)
            .current_dir(&root)
            .args([
                "standalone",
                "--embedded",
                "--composer",
                "original/main.php",
                "tool",
            ])
            .output()
            .unwrap()
    } else {
        build(&root)
    };
    assert!(built.status.success(), "{built:?}");
    fs::remove_dir_all(root.join("original")).unwrap();
    let dest = root.join("new location");
    fs::create_dir(&dest).unwrap();
    let moved = dest.join("receipt");
    fs::rename(root.join("tool"), &moved).unwrap();
    let scratch = tempfile::Builder::new()
        .permissions(fs::Permissions::from_mode(0o700))
        .tempdir_in(&root)
        .unwrap();
    let run = Command::new(&moved)
        .current_dir(&dest)
        .env_clear()
        .env("TMPDIR", scratch.path())
        .env("PATH", "")
        .env("PHPC_TRACE", "1")
        .env("PHPC_VM_TRACE", "1")
        .output()
        .unwrap();
    assert_eq!(run.status, stock.status, "{run:?}");
    assert_eq!(run.stdout, stock.stdout, "{run:?}");
    let trace = String::from_utf8(run.stderr).unwrap();
    for (line, count) in [
        ("phpc_vm main.php", 1),
        ("phpc_vm vendor/autoload.php", 1),
        ("phpc_vm vendor/composer/autoload_real.php", 1),
        ("phpc_vm vendor/composer/ClassLoader.php", 1),
        ("phpc_vm helpers.php", 1),
        ("phpc_vm config/order.php", 1),
        ("phpc_vm src/Pricing.php", 1),
        // The eager helper follows an unsupported declaration and replays overflow.
        ("phpc_native_0 native", 1),
        ("phpc_native_0 fallback", 1),
        // Array reduction and a late numeric string, both from a compiled eager module.
        ("phpc_native_1 native", 1),
        ("phpc_native_1 fallback", 1),
        // Pricing::total is invoked dynamically and via reflection.
        ("phpc_native_2 native", 2),
    ] {
        assert_eq!(
            trace.lines().filter(|s| *s == line).count(),
            count,
            "{line}: {trace}"
        );
    }

    if embedded {
        assert_eq!(fs::read_dir(scratch.path()).unwrap().count(), 0);
        assert_eq!(fs::read_dir(dest).unwrap().count(), 1);
        return;
    }
    let project = fs::read_dir(scratch.path())
        .unwrap()
        .map(|entry| entry.unwrap().path())
        .find(|path| path.join("modules.idx").is_file())
        .expect("missing project cache in private TMPDIR");
    assert_eq!(
        fs::read(project.join("app/lang/label.txt")).unwrap(),
        b"items"
    );
    assert_no_source(&project);
}

#[cfg(target_os = "macos")]
fn assert_rejected(file: &str, source: &str) {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    write(&root.join("original"), file, source);
    let result = build(root);
    assert!(!result.status.success(), "{file}: {result:?}");
    assert!(!root.join("tool").try_exists().unwrap(), "{file}");
    let diagnostic = String::from_utf8_lossy(&result.stderr);
    assert!(diagnostic.contains(file), "{file}: {diagnostic}");
}

#[cfg(target_os = "macos")]
#[test]
fn rejects_unproven_code_before_halt_without_publishing() {
    for reader in [
        "echo substr(file_get_contents($argv[0]), -4);",
        "$read = 'readfile'; $read($_SERVER['SCRIPT_FILENAME']);",
        "include $argv[1];",
        "echo __COMPILER_HALT_OFFSET__;",
        "readfile(__FILE__);",
        "Phar::mapPhar();",
        "?>{<?php echo substr(file_get_contents($argv[0]), -4);",
    ] {
        assert_rejected(
            "src/Payload.php",
            &format!("<?php {reader} __halt_compiler();payload"),
        );
    }
}

#[cfg(target_os = "macos")]
#[test]
fn source_free_composer_vm_omits_halt_payloads() {
    check_halt(false);
}

#[test]
fn embedded_composer_vm_omits_halt_payloads() {
    if std::env::var_os("PHPC_EMBED_RUNTIME").is_none() {
        eprintln!("skipping embedded halt test: PHPC_EMBED_RUNTIME is unset");
        return;
    }
    check_halt(true);
}

// Zend/tests/ns_080.phpt with benign "phar" text and payload keywords after the halt.
const HALT: &str = r#"<?php
namespace foo {
echo "hi pharmacy\n";
}
__HALT_COMPILER();
namespace unprocessed {
file_put_contents('ran', 'x');
echo "PAYLOAD_MARKER\n", __FILE__, __COMPILER_HALT_OFFSET__, $argv[0];
}
?>
===DONE===
"#;

fn check_halt(embedded: bool) {
    // A halt in the entry, then in a sibling loaded after Composer.
    let sibling = r#"<?php
require __DIR__ . '/vendor/autoload.php';
require __DIR__ . '/config/halt.php';
echo nextQuantity(41), "\n";
"#;
    for (main, extra, expected) in [
        // Indirect self-reads must refuse the build.
        (
            "<?php echo substr(file_get_contents($argv[0]), -4); __halt_compiler();DATA",
            None,
            None,
        ),
        (
            sibling,
            Some(
                "<?php $read = 'readfile'; $read($_SERVER['SCRIPT_FILENAME']); __halt_compiler();",
            ),
            None,
        ),
        (HALT, None, Some("hi pharmacy\n")),
        (sibling, Some(HALT), Some("hi pharmacy\n42\n")),
    ] {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        fixture(&root);
        write(&root, "original/main.php", main);
        if let Some(source) = extra {
            write(&root, "original/config/halt.php", source);
        }
        let stock = Command::new("php")
            .current_dir(&root)
            .args(["-n", "original/main.php"])
            .output()
            .unwrap();
        assert!(
            stock.status.success() && stock.stderr.is_empty(),
            "{stock:?}"
        );
        if let Some(expected) = expected {
            assert_eq!(String::from_utf8_lossy(&stock.stdout), expected);
        }
        let built = if embedded {
            Command::new(env!("CARGO_BIN_EXE_phpc"))
                .current_dir(&root)
                .args([
                    "standalone",
                    "--embedded",
                    "--composer",
                    "original/main.php",
                    "tool",
                ])
                .output()
                .unwrap()
        } else {
            build(&root)
        };
        if expected.is_none() {
            assert!(!built.status.success(), "{built:?}");
            assert!(
                String::from_utf8_lossy(&built.stderr).contains("__halt_compiler payload"),
                "{built:?}"
            );
            assert!(!root.join("tool").exists());
            continue;
        }
        assert!(built.status.success(), "{built:?}");
        fs::remove_dir_all(root.join("original")).unwrap();
        let moved = root.join("moved tool");
        fs::rename(root.join("tool"), &moved).unwrap();
        let binary = fs::read(&moved).unwrap();
        assert!(!binary.windows(14).any(|w| w == b"PAYLOAD_MARKER"));
        let scratch = tempfile::tempdir_in(&root).unwrap();
        let run = Command::new(&moved)
            .current_dir(&root)
            .env_clear()
            .env("TMPDIR", scratch.path())
            .env("PATH", "")
            .output()
            .unwrap();
        assert_eq!(run.status, stock.status, "{run:?}");
        assert_eq!(run.stdout, stock.stdout, "{run:?}");
        assert!(run.stderr.is_empty(), "{run:?}");
        assert!(!root.join("ran").exists());
        assert_no_source(scratch.path());
    }
}

#[cfg(target_os = "macos")]
#[test]
fn rejects_blade_template_without_publishing() {
    assert_rejected("resources/views/order.blade.php", "Total: {{ $total }}");
}

#[cfg(target_os = "macos")]
#[test]
fn audit_lists_modules_resources_and_source_blockers_without_execution() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let app = root.join("original");
    write(
        &app,
        "config/hook.php",
        "<?php file_put_contents('executed', 'no');",
    );
    write(&app, "lang/sample.txt", "<?= 123 ?>");
    write(&app, "src/A@B.php", "<?php return 1;");
    write(&app, "src/invalid.php", "<?php function bad( {");
    write(&app, "src/a b.php", "<?php return 2;");
    write(
        &app,
        "resources/views/order.blade.php",
        "Total: {{ $total }}",
    );
    let report = phpc()
        .current_dir(root)
        .args(["audit", "original/main.php"])
        .output()
        .unwrap();
    assert!(
        report.status.success() && report.stderr.is_empty(),
        "{report:?}"
    );
    let json: serde_json::Value = serde_json::from_slice(&report.stdout).unwrap();
    let plan = &json["plan"];
    for name in [
        "main.php",
        "config/hook.php",
        "src/A@B.php",
        "helpers.php",
        "vendor/autoload.php",
    ] {
        assert!(
            plan["modules"]
                .as_array()
                .unwrap()
                .iter()
                .any(|f| f == name),
            "{name}"
        );
    }
    assert!(
        plan["resources"]
            .as_array()
            .unwrap()
            .iter()
            .any(|f| f == "lang/label.txt")
    );
    for file in [
        "lang/sample.txt",
        "src/invalid.php",
        "src/a b.php",
        "resources/views/order.blade.php",
    ] {
        assert!(plan["blocked"][file].is_string(), "{file}");
    }
    assert!(!app.join("executed").exists());
    assert!(!root.join("executed").exists());
}

#[cfg(target_os = "macos")]
#[test]
fn rejects_php_in_assets_without_publishing() {
    assert_rejected("lang/message.txt", "<?= 'Hello' ?>");
    assert_rejected("lang/short.js", "<? echo 42; ?>");
}

const SERVICES_SCHEMA: &str =
    "vendor/symfony/dependency-injection/Loader/schema/dic/services/services-1.0.xsd";

#[test]
fn resource_classification_is_independent_of_short_open_tag() {
    let blocked = "PHP tag in an unclassified resource";
    let cases: &[(&str, &[u8], &str)] = &[
        ("short.js", b"<? echo 42; ?>", blocked),
        ("binary.woff2", b"\0\xff<?$value = 42;", blocked),
        ("tail", b"data<?", blocked),
        ("example.md", b"Example: <?PhP echo 1; ?>", blocked),
        ("echo.html", b"<p><?= 42 ?></p>", blocked),
        ("doc.xml", br#"<?xml version="1.0"?><doc/>"#, blocked),
        ("style.svg", b"<svg><?style color?></svg>", blocked),
        // The exact name of a reviewed resource cannot admit different bytes.
        (SERVICES_SCHEMA, b"<?xml version='1.0'?>", blocked),
        (
            "vendor/symfony/routing/Loader/schema/routing/routing-1.0.xsd",
            b"<?xml version='1.0'?>",
            blocked,
        ),
        (
            "vendor/symfony/translation/Resources/schemas/xml.xsd",
            b"<?xml version='1.0'?><? echo 1; ?>",
            blocked,
        ),
        (
            "vendor/laravel/framework/src/Illuminate/Foundation/resources/exceptions/renderer/dist/scripts.js",
            b"const marker = '<?';",
            blocked,
        ),
        ("safe.bin", b"\xff\0< ?\r\n?>", "resource"),
        ("safe.xml", b"<doc/>", "resource"),
        ("code.php", b"<?php return 42;", "module"),
        ("view.phtml", b"<p><?= 42 ?></p>", "module"),
    ];
    check_resources(cases);
}

fn check_resources(cases: &[(&str, &[u8], &str)]) {
    let dir = tempfile::tempdir().unwrap();
    for (name, bytes, _) in cases {
        let path = dir.path().join(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, bytes).unwrap();
    }
    let expected: Vec<_> = cases.iter().map(|case| case.2).collect();
    for setting in ["short_open_tag=0", "short_open_tag=1"] {
        let output = Command::new("php")
            .current_dir(dir.path())
            .args(["-n", "-d", setting])
            .arg(concat!(env!("CARGO_MANIFEST_DIR"), "/src/source.php"))
            .arg("main.php")
            .arg("0".repeat(cases.len()))
            .arg("")
            .args(cases.iter().map(|case| case.0))
            .output()
            .unwrap();
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let kinds: Vec<String> = serde_json::from_slice(&output.stdout).unwrap();
        assert_eq!(kinds, expected, "{setting}, first path: {}", cases[0].0);
    }
}

#[test]
#[ignore = "requires PHP 8.4 and cached Composer packages for both framework examples"]
fn locked_framework_resources_require_exact_paths_and_bytes() {
    let dir = tempfile::tempdir().unwrap();
    let setup = Command::new("examples/frameworks/setup.sh")
        .arg(dir.path())
        .env("COMPOSER_DISABLE_NETWORK", "1")
        .env_remove("COMPOSER")
        .env_remove("COMPOSER_VENDOR_DIR")
        .output()
        .unwrap();
    assert!(setup.status.success(), "{setup:?}");
    let symfony = dir.path().join("symfony");
    let laravel = dir.path().join("laravel");
    let audit = phpc()
        .arg("audit")
        .arg(symfony.join("console.php"))
        .output()
        .unwrap();
    assert!(audit.status.success(), "{audit:?}");
    let report: serde_json::Value = serde_json::from_slice(&audit.stdout).unwrap();
    let plan = &report["plan"];
    assert_eq!(plan["blocked"], serde_json::json!({}));
    assert_eq!(plan["excluded"], serde_json::json!([]));
    assert!(
        plan["resources"]
            .as_array()
            .unwrap()
            .iter()
            .any(|r| r == SERVICES_SCHEMA)
    );

    check_reviewed_resource(&symfony, SERVICES_SCHEMA);
    for name in [
        "vendor/guzzlehttp/guzzle/UPGRADING.md",
        "vendor/laravel/framework/src/Illuminate/Foundation/resources/exceptions/renderer/dist/scripts.js",
        "vendor/symfony/routing/Loader/schema/routing/routing-1.0.xsd",
        "vendor/symfony/translation/Resources/schemas/xliff-core-1.2-subset.xsd",
        "vendor/symfony/translation/Resources/schemas/xliff-core-1.2-transitional.xsd",
        "vendor/symfony/translation/Resources/schemas/xliff-core-2.0.xsd",
        "vendor/symfony/translation/Resources/schemas/xliff-core-2.2.xsd",
        "vendor/symfony/translation/Resources/schemas/xml.xsd",
    ] {
        check_reviewed_resource(&laravel, name);
    }

    // Routing 7.4.27 ships the 8.2.1 schema without its two "firewall"
    // attributes. Rebuild those bytes from the locked 8.2.1 file.
    let schema = "vendor/symfony/routing/Loader/schema/routing/routing-1.0.xsd";
    let current = fs::read_to_string(laravel.join(schema)).unwrap();
    let firewall = "    <xsd:attribute name=\"firewall\" type=\"xsd:string\" />\n";
    assert_eq!(current.matches(firewall).count(), 2);
    let older = tempfile::tempdir().unwrap();
    let path = older.path().join(schema);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(&path, current.replace(firewall, "")).unwrap();
    check_reviewed_resource(older.path(), schema);
}

fn check_reviewed_resource(project: &Path, name: &str) {
    let blocked = "PHP tag in an unclassified resource";
    let bytes = fs::read(project.join(name)).unwrap();
    let moved = format!("other/{name}");
    check_resources(&[(name, &bytes, "resource"), (&moved, &bytes, blocked)]);

    let mut changed = bytes.clone();
    *changed.last_mut().unwrap() ^= 1;
    check_resources(&[(name, &changed, blocked)]);
    for tag in [
        b"<? echo 42; ?>".as_slice(),
        b"<?php echo 42; ?>",
        b"<?= 42 ?>",
    ] {
        let injected = [bytes.as_slice(), tag].concat();
        check_resources(&[(name, &injected, blocked)]);
    }
}

#[cfg(target_os = "macos")]
#[test]
fn compiler_warnings_are_replayed_only_for_loaded_modules() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().canonicalize().unwrap();
    fixture(&root);
    let app = root.join("original");
    write(
        &app,
        "main.php",
        r#"<?php
echo "before\n";
require_once __DIR__.'/config/warn.php';
require_once __DIR__.'/config/warn.php';
echo "after\n";
"#,
    );
    write(&app, "config/warn.php", r#"<?php echo "\542\n";"#);
    write(&app, "config/unused.php", r#"<?php echo "\400";"#);
    let stock = Command::new("php")
        .arg("-n")
        .arg(app.join("main.php"))
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let expected = String::from_utf8(stock.stdout)
        .unwrap()
        .replace(app.to_str().unwrap(), "/__phpc__");
    assert_eq!(
        expected.matches("Octal escape sequence overflow").count(),
        1
    );
    let built = build(&root);
    assert!(built.status.success(), "{built:?}");
    assert!(!String::from_utf8_lossy(&built.stderr).contains("Octal escape"));
    fs::remove_dir_all(app).unwrap();
    for _ in 0..2 {
        let run = Command::new(root.join("tool"))
            .env("TMPDIR", &root)
            .output()
            .unwrap();
        assert_eq!(run.status, stock.status, "{run:?}");
        assert_eq!(run.stderr, stock.stderr);
        assert_eq!(run.stdout, expected.as_bytes(), "{run:?}");
    }
}

#[test]
fn embedded_assets_are_seekable_and_distinct_from_code() {
    let Some(runtime) = std::env::var_os("PHPC_EMBED_RUNTIME") else {
        eprintln!("skipping embedded resource test: PHPC_EMBED_RUNTIME is unset");
        return;
    };
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let app = root.join("original");
    write(&app, "lang/a \"quote\".txt", "foo\0bar");
    write(&app, "lang/empty.txt", "");
    write(&app, "lang/excluded.md", "do not ship");
    write(
        &app,
        "main.php",
        r#"<?php
$path = __DIR__.'/lang/a "quote".txt';
$f = fopen($path, 'rb');
if (filesize($path) !== 7 || fseek($f, 3) !== 0 || fread($f, 4) !== "\0bar" ||
    file_get_contents(__DIR__.'/lang/empty.txt') !== '' ||
    @fopen($path, 'r+') !== false || @file_get_contents(__FILE__) !== false ||
    file_exists(__DIR__.'/lang/excluded.md') || file_exists(__DIR__.'/lang/unsafe.txt')) exit(3);
$db = new PDO('sqlite::memory:');
echo $db->query('SELECT 6 * 7')->fetchColumn(), PHP_EOL;
"#,
    );
    write(root, "policy.json", r#"{"exclude":["lang/excluded.md"]}"#);
    let build = || {
        phpc()
            .env("PHPC_EMBED_RUNTIME", &runtime)
            .args(["standalone", "--embedded", "--composer", "--policy"])
            .arg(root.join("policy.json"))
            .arg(app.join("main.php"))
            .arg(root.join("tool"))
            .output()
            .unwrap()
    };
    for source in ["<?php echo 99;", "<? echo 42; ?>", "<?style color?>"] {
        write(&app, "lang/unsafe.txt", source);
        let rejected = build();
        assert!(!rejected.status.success() && !root.join("tool").try_exists().unwrap());
        assert!(
            String::from_utf8_lossy(&rejected.stderr)
                .contains("lang/unsafe.txt: PHP tag in an unclassified resource"),
            "{rejected:?}"
        );
    }
    fs::remove_file(app.join("lang/unsafe.txt")).unwrap();
    let built = build();
    assert!(built.status.success(), "{built:?}");
    fs::remove_dir_all(&app).unwrap();
    let run = Command::new(root.join("tool"))
        .env_clear()
        .current_dir(root)
        .output()
        .unwrap();
    assert!(run.status.success() && run.stderr.is_empty(), "{run:?}");
    assert_eq!(run.stdout, b"42\n");
}

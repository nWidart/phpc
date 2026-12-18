use std::fs;
use std::path::Path;
use std::process::{Command, Output};

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn run(cwd: &Path, args: &[&str]) -> Output {
    Command::new(PHPC)
        .current_dir(cwd)
        .env("PHPC_TRACE", "1")
        .args(args)
        .output()
        .unwrap()
}

fn rejected(result: Output, diagnostic: &str) {
    assert!(!result.status.success(), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
    assert!(
        String::from_utf8_lossy(&result.stderr).contains(diagnostic),
        "{result:?}"
    );
}

#[test]
fn virtual_paths_preserve_dynamic_php_and_directory_lookups() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    let src = cwd.join("src");
    fs::create_dir_all(src.join("lib")).unwrap();
    fs::write(src.join("main.php"),r#"<?php
declare(strict_types=1);
function doubleIt(int $n): int {return $n * 2;}
require 'lib.php';
require_once __DIR__.'/lib.php';
if ((@include __DIR__.'/absent.php') !== false) exit(5);
$x=3;
$items=iterator_to_array(items($x));
$f=new Fiber(fn() => Fiber::suspend([Mode::One->value, (new Thing)->magic()]));
$ref=new ReflectionFunction('items');
$path = __DIR__.'/lib/../lib/';
$it = new DirectoryIterator($path);
foreach ([1, 2] as $round) {
    $found = [];
    foreach ($it as $file) if ($file->isFile()) $found[] = $file->getFilename();
    sort($found);
    echo json_encode($found), PHP_EOL;
}
echo json_encode([$x,$items,$f->start(),$ref->getAttributes()[0]->getName(),$ref->getStartLine(),
 file_exists(__DIR__.'/lib.php'), is_file($ref->getFileName()), is_dir($path),
 realpath($path.'a.php') === __DIR__.'/lib/a.php', realpath(__DIR__) === __DIR__,
 realpath($path.'none') === false, realpath('.') === getcwd(), is_file($path.'a.php'), file_exists($path.'missing.php'), scandir($path), scandir(__DIR__)]),PHP_EOL;
"#).unwrap();
    fs::write(src.join("lib.php"),r#"<?php
enum Mode: string { case One='one'; }
#[Attribute] class Tag {}
trait Extras { public function __call($method,$args) {return $method;} }
class Thing { use Extras; }
#[Tag]
function items(&$x): Generator {
 $f = static fn($v) => doubleIt($v);
 try { yield $f($x++); throw new Exception('test'); } catch (Exception $e) {yield $e->getMessage();} finally {++$x;}
}
"#).unwrap();
    for file in ["lib/b.php", "lib/a.php"] {
        fs::write(
            src.join(file),
            "<?php throw new Exception('must stay lazy');",
        )
        .unwrap();
    }
    let stock = Command::new("php")
        .current_dir(cwd)
        .args(["-n", "src/main.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let result = run(
        cwd,
        &[
            "pack",
            "src/main.php",
            "package",
            "lib.php",
            "lib/a.php",
            "lib/b.php",
        ],
    );
    assert!(result.status.success(), "{result:?}");
    fs::remove_dir_all(src).unwrap();
    let result = run(cwd, &["exec", "package"]);
    assert_eq!(result.status, stock.status, "{result:?}");
    assert_eq!(
        String::from_utf8_lossy(&result.stdout),
        String::from_utf8_lossy(&stock.stdout)
    );
    assert_eq!(result.stderr, b"phpc_native_0 native\n");
}

#[test]
fn relocated_modules_run_without_source_and_reject_damage_before_entry() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    let src = cwd.join("source");
    fs::create_dir_all(src.join("lib")).unwrap();
    fs::write(
        src.join("app.php"),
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
file_put_contents("executed", "yes");
echo __FILE__, " ", $argv[0], " ", $argv[1], " ", $argc, PHP_EOL;
if ($_SERVER['argv'] !== $argv || $_SERVER['SCRIPT_FILENAME'] !== __FILE__) exit(1);
require_once __FILE__;
require_once __DIR__.'/lib/helper.php';
require_once __DIR__.'/lib/./helper.php';
echo implode(" ", get_included_files()), PHP_EOL;
var_dump(value());
try { add(PHP_INT_MAX, 1); } catch (TypeError $e) {echo $e->getMessage();}
exit(23);
"#,
    )
    .unwrap();
    fs::write(
        src.join("lib/helper.php"),
        "<?php function value() { return add(series(8),fees([['cost'=>49],['cost'=>65]])); }",
    )
    .unwrap();
    let source_root = src.canonicalize().unwrap();
    let stock = Command::new("php")
        .current_dir(cwd)
        .arg("-n")
        .arg(source_root.join("app.php"))
        .arg("--test")
        .output()
        .unwrap();
    assert_eq!(stock.status.code(), Some(23), "{stock:?}");
    fs::remove_file(cwd.join("executed")).unwrap();
    let args = ["pack", "source/app.php", "bundle", "lib/helper.php"];
    let result = run(cwd, &args);
    assert!(result.status.success(), "{result:?}");
    assert!(!cwd.join("executed").exists());
    assert!(!run(cwd, &args).status.success());
    let moved = cwd.join("moved");
    fs::rename(cwd.join("bundle"), &moved).unwrap();
    fs::remove_dir_all(&src).unwrap();
    assert_eq!(fs::read_dir(&moved).unwrap().count(), 3);
    let args = ["exec", "moved", "--test"];
    let result = run(cwd, &args);
    assert_eq!(result.status, stock.status, "{result:?}");
    let stdout = String::from_utf8(result.stdout).unwrap();
    assert!(stdout.starts_with("/__phpc__/app.php /__phpc__/app.php --test 2\n"));
    assert_eq!(
        stdout,
        String::from_utf8(stock.stdout)
            .unwrap()
            .replace(source_root.to_str().unwrap(), "/__phpc__")
    );
    assert_eq!(
        result.stderr,
        b"phpc_native_1 native\nphpc_native_2 native\nphpc_native_0 native\nphpc_native_0 fallback\n"
    );
    fs::remove_file(cwd.join("executed")).unwrap();

    for file in [
        "native.so",
        "modules/lib/helper.php.bin",
        "modules/app.php.bin",
    ] {
        let path = moved.join(file);
        let original = fs::read(&path).unwrap();
        assert!(!original.is_empty());
        fs::write(&path, b"damaged").unwrap();
        rejected(run(cwd, &args), "checksum mismatch");
        fs::write(path, original).unwrap();
    }
    let missing = moved.join("modules/lib/helper.php.bin");
    let original_module = fs::read(&missing).unwrap();
    fs::remove_file(&missing).unwrap();
    rejected(run(cwd, &args), "cannot read bundle file");
    fs::write(&missing, original_module).unwrap();
    let path = moved.join("manifest.json");
    let original: serde_json::Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    for (field, value, message) in [
        ("runtime", "other", "requires the original PHP"),
        (
            "system_id",
            "00000000000000000000000000000000",
            "system ID mismatch",
        ),
        ("system_id", "../", "invalid Zend system ID"),
    ] {
        let mut bad = original.clone();
        bad[field] = value.into();
        fs::write(&path, bad.to_string()).unwrap();
        rejected(run(cwd, &args), message);
    }
    assert!(!cwd.join("executed").exists());
}

#[test]
fn vm_only_pack_and_invalid_inputs() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    fs::write(cwd.join("app.php"), "<?php echo strtoupper($argv[1]);").unwrap();
    for name in ["../other.php", "/abs.php", "lib//a.php", "a.txt"] {
        rejected(
            run(cwd, &["pack", "app.php", "out", name]),
            "invalid relative",
        );
    }
    rejected(
        run(cwd, &["pack", "app.php", "out", "app.php"]),
        "duplicate module",
    );
    fs::write(cwd.join("payload.php"), "<?php __halt_compiler();data").unwrap();
    rejected(run(cwd, &["pack", "payload.php", "out"]), "cannot pack");
    fs::write(
        cwd.join("payload.php"),
        "header<?php __halt_compiler();data",
    )
    .unwrap();
    rejected(
        run(cwd, &["pack", "app.php", "out", "payload.php"]),
        "cannot pack",
    );
    let result = run(cwd, &["pack", "app.php", "out"]);
    assert!(result.status.success(), "{result:?}");
    fs::remove_file(cwd.join("app.php")).unwrap();
    let result = run(cwd, &["exec", "out", "hello"]);
    assert!(result.status.success(), "{result:?}");
    assert_eq!(result.stdout, b"HELLO");
    assert!(result.stderr.is_empty());
}

#[test]
fn ini_reads_use_real_streams_even_for_virtual_paths() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    fs::write(cwd.join("settings.ini"), "answer=42\n").unwrap();
    fs::write(cwd.join("lib.php"), "<?php echo 'loaded', PHP_EOL;").unwrap();
    fs::write(
        cwd.join("app.php"),
        r#"<?php
set_error_handler(function ($level, $message) {
    if ($level !== E_WARNING || !str_contains($message, 'Failed to open stream')) {
        throw new Exception($message);
    }
    echo "missing\n";
});
var_dump(parse_ini_file(__DIR__ . '/missing.ini', true, INI_SCANNER_RAW));
var_dump(parse_ini_file(__FILE__, false, 100));
restore_error_handler();
echo parse_ini_file('settings.ini')['answer'], PHP_EOL;
require_once __DIR__ . '/lib.php';
include_once __DIR__ . '/./lib.php';
"#,
    )
    .unwrap();
    let packed = run(cwd, &["pack", "app.php", "bundle", "lib.php"]);
    assert!(packed.status.success(), "{packed:?}");
    fs::remove_file(cwd.join("app.php")).unwrap();
    fs::remove_file(cwd.join("lib.php")).unwrap();
    let result = run(cwd, &["exec", "bundle"]);
    assert!(result.status.success(), "{result:?}");
    assert_eq!(
        result.stdout,
        b"missing\nbool(false)\nmissing\nbool(false)\n42\nloaded\n"
    );
    assert!(result.stderr.is_empty(), "{result:?}");
}

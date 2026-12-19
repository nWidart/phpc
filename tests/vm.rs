use std::fs;
use std::path::Path;
use std::process::{Command, Output};

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

fn run(cwd: &Path, args: &[&str]) -> Output {
    phpc()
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
    foreach ($it as $file) if ($file->isFile()) {
        $found[] = $file->getFilename();
        if ($file->getRealPath() !== __DIR__.'/lib/'.$file->getFilename()) exit(7);
    }
    sort($found);
    echo json_encode($found), PHP_EOL;
}
class FinderFile extends SplFileInfo {
    public function getPathname(): string { throw new Exception('must not dispatch'); }
}
$files = new RecursiveDirectoryIterator(__DIR__, FilesystemIterator::SKIP_DOTS);
$found = [];
foreach (new RecursiveIteratorIterator($files) as $file) {
    $found[] = $file->getRealPath() === $file->getPathname();
}
echo json_encode([$found,
 (new FinderFile($path.'a.php'))->getRealPath() === __DIR__.'/lib/a.php',
 (new SplFileInfo($path.'none'))->getRealPath() === false,
 (new SplFileInfo(__DIR__))->getRealPath() === __DIR__,
 (new SplFileInfo('.'))->getRealPath() === getcwd()]), PHP_EOL;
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
    for name in [
        "../other.php",
        "/abs.php",
        "lib//a.php",
        "a.txt",
        "../other.inc",
        "/abs.inc",
        "lib//a.inc",
    ] {
        rejected(
            run(cwd, &["pack", "app.php", "out", name]),
            "invalid relative",
        );
    }
    fs::write(cwd.join("entry.inc"), "<?php echo 1;").unwrap();
    rejected(run(cwd, &["pack", "entry.inc", "out"]), "invalid relative");
    rejected(
        run(cwd, &["pack", "app.php", "out", "app.php"]),
        "duplicate module",
    );
    fs::write(
        cwd.join("payload.php"),
        "<?php echo __COMPILER_HALT_OFFSET__; __halt_compiler();data",
    )
    .unwrap();
    rejected(run(cwd, &["pack", "payload.php", "out"]), "cannot pack");
    fs::write(
        cwd.join("payload.php"),
        "header<?php Phar::mapPhar(); __halt_compiler();data",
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
    fs::write(cwd.join("lib.inc"), "<?php echo 'loaded', PHP_EOL;").unwrap();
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
require_once __DIR__ . '/lib.inc';
include_once __DIR__ . '/./lib.inc';
"#,
    )
    .unwrap();
    let packed = run(cwd, &["pack", "app.php", "bundle", "lib.inc"]);
    assert!(packed.status.success(), "{packed:?}");
    fs::remove_file(cwd.join("app.php")).unwrap();
    fs::remove_file(cwd.join("lib.inc")).unwrap();
    let result = run(cwd, &["exec", "bundle"]);
    assert!(result.status.success(), "{result:?}");
    assert_eq!(
        result.stdout,
        b"missing\nbool(false)\nmissing\nbool(false)\n42\nloaded\n"
    );
    assert!(result.stderr.is_empty(), "{result:?}");
}

#[test]
fn diagnostics_replay_at_execution_on_the_stock_cli_channels() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    let entry = cwd.join("app.php");
    fs::write(
        &entry,
        r#"<?php
echo ini_get("display_errors"), "\n";
echo "\542\n";
fwrite(STDERR, "explicit stderr\n");
trigger_error("runtime", E_USER_WARNING);
require __DIR__ . '/lib.php';
eval('-');
"#,
    )
    .unwrap();
    fs::write(cwd.join("lib.php"), r#"<?php echo "\400";"#).unwrap();
    let stock = Command::new("php").arg("-n").arg(&entry).output().unwrap();
    assert_eq!(stock.status.code(), Some(255), "{stock:?}");
    let expected = String::from_utf8(stock.stdout)
        .unwrap()
        .replace(cwd.to_str().unwrap(), "/__phpc__");
    assert_eq!(
        expected.matches("Octal escape sequence overflow").count(),
        2
    );
    assert!(expected.contains("Parse error") && expected.contains("runtime"));
    let packed = run(&cwd, &["pack", "app.php", "bundle", "lib.php"]);
    assert!(
        packed.status.success() && packed.stderr.is_empty(),
        "{packed:?}"
    );
    fs::remove_file(entry).unwrap();
    fs::remove_file(cwd.join("lib.php")).unwrap();
    let output = run(&cwd, &["exec", "bundle"]);
    assert_eq!(output.status, stock.status, "{output:?}");
    assert_eq!(output.stderr, stock.stderr);
    assert_eq!(output.stdout, expected.as_bytes());
}

#[cfg(unix)]
#[test]
fn cli_reports_terminated_php_processes() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    // Forward setup probes and terminate only the application process.
    let php = cwd.join("php");
    fs::write(
        &php,
        "#!/bin/sh\ncase \" $* \" in *' -f '*) kill -TERM $$ ;; esac\nexec \"$REAL_PHP\" \"$@\"\n",
    )
    .unwrap();
    use std::os::unix::fs::PermissionsExt;
    fs::set_permissions(&php, fs::Permissions::from_mode(0o755)).unwrap();
    let real = Command::new("php")
        .args(["-n", "-r", "echo PHP_BINARY;"])
        .output()
        .unwrap();
    fs::write(cwd.join("app.php"), "<?php echo 'unreachable';").unwrap();
    assert!(run(cwd, &["pack", "app.php", "bundle"]).status.success());
    for args in [["run", "app.php"], ["exec", "bundle"]] {
        let out = phpc()
            .current_dir(cwd)
            .env("REAL_PHP", String::from_utf8_lossy(&real.stdout).as_ref())
            .env(
                "PATH",
                format!("{}:{}", cwd.display(), std::env::var("PATH").unwrap()),
            )
            .args(args)
            .output()
            .unwrap();
        assert_eq!(out.status.code(), Some(143), "{out:?}");
        assert_eq!(out.stderr, b"phpc: PHP terminated by signal 15\n");
    }
}

#[test]
fn pack_reports_original_compile_errors_without_running_input() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    let script = cwd.join("bad.php");
    for invalid in [
        "function broken( {",
        "function broken(): never { return; }",
        r#"echo "\542"; function broken(): never { return; }"#,
    ] {
        fs::write(
            &script,
            format!("<?php\nfile_put_contents('ran','yes');\n{invalid}\n"),
        )
        .unwrap();
        let stock = Command::new("php")
            .current_dir(&cwd)
            .arg("-n")
            .arg(&script)
            .output()
            .unwrap();
        assert_eq!(stock.status.code(), Some(255), "{stock:?}");
        assert!(!stock.stdout.is_empty());
        for args in [
            &["pack", "bad.php", "bundle"][..],
            &["pack", "--files", "bad.php", "bundle"],
        ] {
            let result = run(&cwd, args);
            assert_eq!(result.status, stock.status, "{result:?}");
            assert_eq!(result.stdout, stock.stdout);
            assert_eq!(result.stderr, stock.stderr);
            assert!(!cwd.join("bundle").exists());
        }
    }
    fs::write(
        cwd.join("main.php"),
        "<?php file_put_contents('ran','yes');",
    )
    .unwrap();
    let result = run(&cwd, &["pack", "main.php", "bundle", "bad.php"]);
    assert_eq!(result.status.code(), Some(255), "{result:?}");
    assert!(String::from_utf8_lossy(&result.stdout).contains("bad.php on line 3"));
    assert!(!cwd.join("ran").exists());
    assert!(!cwd.join("bundle").exists());
}

#[test]
fn local_mode_uses_real_paths_for_data_but_executes_only_packed_modules() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    let app = cwd.join("app.php");
    fs::create_dir(cwd.join("lib")).unwrap();
    fs::write(cwd.join("lib/helper.inc"), "<?php echo __FILE__, PHP_EOL;").unwrap();
    fs::write(
        &app,
        r#"<?php
if (__FILE__ !== $argv[0] || __FILE__ !== $_SERVER['SCRIPT_FILENAME']) exit(9);
var_dump(__FILE__, __DIR__, file_get_contents(__FILE__));
$ini = __DIR__ . '/test.ini';
file_put_contents($ini, "answer=42");
var_dump(parse_ini_file($ini));
unlink($ini);
require_once __DIR__.'/lib/./helper.inc';
include_once __DIR__.'/lib/helper.inc';
var_dump(get_included_files());
"#,
    )
    .unwrap();
    #[cfg(unix)]
    {
        std::os::unix::fs::symlink(&app, cwd.join("alias.php")).unwrap();
        rejected(
            run(&cwd, &["pack", "--local", "alias.php", "bundle"]),
            "symlink",
        );
        rejected(
            run(&cwd, &["pack", "--local", "app.php", "bundle", "alias.php"]),
            "declared path",
        );
    }
    let packed = run(
        &cwd,
        &["pack", "--local", "app.php", "bundle", "lib/helper.inc"],
    );
    assert!(packed.status.success(), "{packed:?}");
    let stock = Command::new("php").arg("-n").arg(&app).output().unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let out = run(&cwd, &["exec", "bundle"]);
    assert_eq!(out.status, stock.status, "{out:?}");
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(out.stderr, stock.stderr);
    // Reads should see modified bytes, code must still use the packed copies.
    fs::write(&app, "<?php exit(88);").unwrap();
    fs::remove_file(cwd.join("lib/helper.inc")).unwrap();
    let out = run(&cwd, &["exec", "bundle"]);
    assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
    let stdout = String::from_utf8(out.stdout).unwrap();
    assert!(stdout.contains("<?php exit(88);") && stdout.contains("answer"));
    assert_eq!(stdout.matches("helper.inc").count(), 2);

    let manifest = cwd.join("bundle/manifest.json");
    let mut bad: serde_json::Value = serde_json::from_slice(&fs::read(&manifest).unwrap()).unwrap();
    bad["format"] = 1.into();
    fs::write(&manifest, bad.to_string()).unwrap();
    rejected(run(&cwd, &["exec", "bundle"]), "invalid VM bundle");
    bad["format"] = 2.into();
    for invalid in [
        "/tmp/../../escape",
        "relative",
        "/tmp/bad]",
        "//tmp",
        "/__phpc__",
    ] {
        bad["local_root"] = invalid.into();
        fs::write(&manifest, bad.to_string()).unwrap();
        rejected(run(&cwd, &["exec", "bundle"]), "invalid local root");
    }
}

// Literal output, inline HTML, benign "phar" text and payload keywords after the halt.
const HALT_MAIN: &str = r#"<?php
namespace App;
echo "main pharmacy\n", 42, "\n";
?>
<p>html</p>
<?php __halt_compiler(); <?php file_put_contents('ran', 'x');
echo "PAYLOAD_MARKER\n", __FILE__, __COMPILER_HALT_OFFSET__, Phar::running(); ?>
PAYLOAD_MARKER
"#;

// Zend/tests/ns_080.phpt: the halt follows bracketed namespaces.
const HALT_LIB: &str = r#"<?php
namespace Lib {
echo "hi\n";
}
__HALT_COMPILER();
namespace unprocessed {
readfile(__FILE__);
echo "PAYLOAD_MARKER\n";
}
?>
===DONE===
"#;

fn contains(dir: &Path, needle: &[u8]) -> bool {
    fs::read_dir(dir).unwrap().any(|entry| {
        let path = entry.unwrap().path();
        if path.is_dir() {
            contains(&path, needle)
        } else {
            fs::read(&path)
                .unwrap()
                .windows(needle.len())
                .any(|w| w == needle)
        }
    })
}

fn stock(cwd: &Path, entry: &str) -> Output {
    Command::new("php")
        .current_dir(cwd)
        .args(["-n", entry])
        .output()
        .unwrap()
}

#[test]
fn source_free_bundles_run_code_before_halt_without_shipping_payloads() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    // A halt in the entry, then in a sibling module.
    for (files, args, expected) in [
        (
            &[("main.php", HALT_MAIN)][..],
            &["main.php"][..],
            "main pharmacy\n42\n<p>html</p>\n",
        ),
        (
            &[
                (
                    "app.php",
                    "<?php require __DIR__ . '/lib.inc'; echo \"main\\n\";",
                ),
                ("lib.inc", HALT_LIB),
            ][..],
            &["app.php", "lib.inc"][..],
            "hi\nmain\n",
        ),
    ] {
        for (name, source) in files {
            fs::write(cwd.join(name), source).unwrap();
        }
        let stock = stock(&cwd, args[0]);
        assert!(
            stock.status.success() && stock.stderr.is_empty(),
            "{stock:?}"
        );
        assert_eq!(String::from_utf8_lossy(&stock.stdout), expected);
        let mut pack = vec!["pack", args[0], "bundle"];
        pack.extend(&args[1..]);
        let packed = run(&cwd, &pack);
        assert!(packed.status.success(), "{packed:?}");
        assert!(!contains(&cwd.join("bundle"), b"PAYLOAD_MARKER"));
        for (name, _) in files {
            fs::remove_file(cwd.join(name)).unwrap();
        }
        for name in ["bundle", "moved"] {
            let out = run(&cwd, &["exec", name]);
            assert_eq!(out.status, stock.status, "{out:?}");
            assert_eq!(out.stdout, stock.stdout);
            assert!(out.stderr.is_empty(), "{out:?}");
            if name == "bundle" {
                fs::rename(cwd.join(name), cwd.join("moved")).unwrap();
            }
        }
        fs::remove_dir_all(cwd.join("moved")).unwrap();
        assert!(!cwd.join("ran").exists());
    }
}

#[test]
fn source_free_bundles_refuse_unproven_code_before_halt() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    fs::write(cwd.join("app.php"), "<?php require __DIR__.'/lib.inc';").unwrap();
    for script in [
        // Indirect self-reads that name neither __FILE__ nor the offset.
        "echo substr(file_get_contents($argv[0]), -4);",
        "$read = 'readfile'; $read($_SERVER['SCRIPT_FILENAME']);",
        "echo get_included_files()[0];",
        "include $argv[1];",
        "readfile(__FILE__);",
        "echo __COMPILER_HALT_OFFSET__;",
        "\\Phar::mapPhar('app.phar');",
        "echo PHP_EOL;",
        "echo \"$x\";",
        // Inline HTML braces must not hide a read behind a guessed nesting depth.
        "?>{<?php echo substr(file_get_contents($argv[0]), -4);",
        "?>}<?php echo substr(file_get_contents($argv[0]), -4);",
        "echo \"}\"; readfile($argv[0]);",
    ] {
        let source = format!("<?php namespace A; {script} __halt_compiler();DATA");
        fs::write(cwd.join("lib.inc"), &source).unwrap();
        fs::write(cwd.join("entry.php"), &source).unwrap();
        rejected(run(&cwd, &["pack", "entry.php", "out"]), "may read it");
        rejected(
            run(&cwd, &["pack", "app.php", "out", "lib.inc"]),
            "may read it",
        );
        assert!(!cwd.join("out").exists());
        // Local bundles read the original payload, so the same files pack there.
        let local = run(&cwd, &["pack", "--local", "entry.php", "local"]);
        assert!(local.status.success(), "{local:?}");
        if script.starts_with("echo substr") {
            let stock = stock(&cwd, "entry.php");
            assert_eq!(stock.stdout, b"DATA");
            let out = run(&cwd, &["exec", "local"]);
            assert_eq!((out.status, out.stdout), (stock.status, stock.stdout));
        }
        fs::remove_dir_all(cwd.join("local")).unwrap();
    }
    // Zend rejects a halt inside a block, so packing reports the stock diagnostic.
    for script in [
        "<?php namespace A { __halt_compiler(); }",
        "<?php namespace A; if (1) { __halt_compiler(); }",
    ] {
        fs::write(cwd.join("entry.php"), script).unwrap();
        let stock = stock(&cwd, "entry.php");
        assert_eq!(stock.status.code(), Some(255), "{stock:?}");
        let result = run(&cwd, &["pack", "entry.php", "out"]);
        assert_eq!(result.status, stock.status, "{result:?}");
        assert_eq!(result.stdout.trim_ascii(), stock.stdout.trim_ascii());
        assert!(!cwd.join("out").exists());
    }
}

#[test]
fn local_mode_preserves_halt_offsets_and_loads_packed_relative_includes() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    fs::write(cwd.join("lib.inc"), "<?php echo 'original:';").unwrap();
    fs::write(
        cwd.join("app.php"),
        r#"<?php
require 'lib.inc';
echo substr(file_get_contents(__FILE__), __COMPILER_HALT_OFFSET__);
__halt_compiler();payload"#,
    )
    .unwrap();
    let packed = run(&cwd, &["pack", "--local", "app.php", "bundle", "lib.inc"]);
    assert!(packed.status.success(), "{packed:?}");
    fs::write(cwd.join("lib.inc"), "<?php exit(88);").unwrap();
    let result = run(&cwd, &["exec", "bundle"]);
    assert!(
        result.status.success() && result.stderr.is_empty(),
        "{result:?}"
    );
    assert_eq!(result.stdout, b"original:payload");
}

#[test]
fn files_bundle_moves_without_originals_and_checks_resources_before_running() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    let src = cwd.join("source");
    fs::create_dir_all(src.join("lib")).unwrap();
    fs::create_dir_all(src.join("data")).unwrap();
    fs::write(src.join("data/input.ini"), "answer=41").unwrap();
    fs::write(src.join("data/raw.bin"), [0, 0xff, 1]).unwrap();
    fs::write(src.join("secret"), "unlisted").unwrap();
    fs::write(
        src.join("lib/math.inc"),
        r#"<?php
function answer() { return parse_ini_file(dirname(__DIR__).'/data/input.ini')['answer'] + 1; }
"#,
    )
    .unwrap();
    fs::write(
        src.join("app.php"),
        r#"<?php
file_put_contents("executed", "yes");
require_once 'lib/math.inc';
require_once __DIR__ . '/lib/./math.inc';
if (file_exists(__DIR__.'/secret') || __FILE__ !== realpath($argv[0])) exit(10);
echo __FILE__, PHP_EOL, answer(), PHP_EOL;
echo bin2hex(file_get_contents(__DIR__ . '/data/raw.bin')), PHP_EOL;
echo substr(file_get_contents(__FILE__), __COMPILER_HALT_OFFSET__), PHP_EOL;
$state = __DIR__ . '/state';
file_put_contents($state, 'x', FILE_APPEND);
echo file_get_contents($state), PHP_EOL;
__halt_compiler();tail"#,
    )
    .unwrap();
    let packed = run(
        &cwd,
        &[
            "pack",
            "--files",
            "source/app.php",
            "bundle",
            "lib/math.inc",
            "--asset",
            "data/input.ini",
            "--asset",
            "data/raw.bin",
        ],
    );
    assert!(packed.status.success(), "{packed:?}");
    assert!(!cwd.join("executed").exists());
    fs::remove_dir_all(&src).unwrap();
    for (name, state) in [("bundle", "x"), ("moved app", "xx")] {
        let out = run(&cwd, &["exec", name]);
        assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
        assert_eq!(
            String::from_utf8(out.stdout).unwrap(),
            format!(
                "{}/{name}/files/app.php\n42\n00ff01\ntail\n{state}\n",
                cwd.display()
            )
        );
        fs::remove_file(cwd.join("executed")).unwrap();
        if name == "bundle" {
            fs::rename(cwd.join(name), cwd.join("moved app")).unwrap();
        }
    }
    for file in [
        "files/data/input.ini",
        "files/app.php",
        "modules/lib/math.inc.bin",
        "native.so",
    ] {
        let path = cwd.join("moved app").join(file);
        let original = fs::read(&path).unwrap();
        fs::write(&path, "changed").unwrap();
        rejected(run(&cwd, &["exec", "moved app"]), "checksum mismatch");
        assert!(!cwd.join("executed").exists());
        fs::write(path, original).unwrap();
    }
    let moved = cwd.join("moved app");
    let path = moved.join("manifest.json");
    let original: serde_json::Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    assert_eq!(original["format"], 3);
    let mut incomplete = original.clone();
    incomplete["files"]["hashes"]
        .as_object_mut()
        .unwrap()
        .remove("lib/math.inc");
    fs::write(&path, incomplete.to_string()).unwrap();
    rejected(
        run(&cwd, &["exec", "moved app"]),
        "missing file for compiled module",
    );
    let mut escaped = original.clone();
    escaped["files"]["hashes"]["../entry.vm.php"] = original["files"]["rewritten"].clone();
    fs::write(&path, escaped.to_string()).unwrap();
    rejected(run(&cwd, &["exec", "moved app"]), "invalid bundle file");
    fs::write(&path, original.to_string()).unwrap();
    #[cfg(unix)]
    {
        let data = moved.join("files/data");
        fs::rename(&data, cwd.join("outside")).unwrap();
        std::os::unix::fs::symlink(cwd.join("outside"), &data).unwrap();
        rejected(run(&cwd, &["exec", "moved app"]), "without symlinks");
    }
    assert!(!cwd.join("executed").exists());
}

#[test]
fn files_bundle_rejects_escaping_duplicate_and_missing_inputs() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    fs::write(cwd.join("entry.php"), "<?php exit(1);").unwrap();
    #[cfg(unix)]
    std::os::unix::fs::symlink("entry.php", cwd.join("alias")).unwrap();
    for item in [
        "../secret",
        "/abs",
        "bad//path",
        "entry.php",
        "alias",
        "missing",
    ] {
        let output = run(
            cwd,
            &["pack", "--files", "entry.php", "out", "--asset", item],
        );
        assert!(!output.status.success(), "{item} {output:?}");
        assert!(!cwd.join("out").exists());
    }
}

#[test]
fn files_bundle_preserves_native_dispatch_and_binary_reads_after_relocation() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    let script = r#"<?php
declare(strict_types=1);
function add(int $a, int $b): int { return $a + $b; }
echo add(19,23), " ", hash_file("sha256", __FILE__), "\n";
require __DIR__ . '/payload.inc';
"#;
    fs::write(cwd.join("main.php"), script).unwrap();
    fs::write(cwd.join("payload.inc"),
        b"<?php echo substr(file_get_contents(__FILE__), __COMPILER_HALT_OFFSET__); __halt_compiler();\x00\xff").unwrap();
    let stock = Command::new("php")
        .current_dir(&cwd)
        .args(["-n", "main.php"])
        .output()
        .unwrap();
    assert!(stock.status.success() && stock.stdout.ends_with(b"\x00\xff"));
    let packed = run(
        &cwd,
        &["pack", "--files", "main.php", "bundle", "payload.inc"],
    );
    assert!(packed.status.success(), "{packed:?}");
    fs::remove_file(cwd.join("main.php")).unwrap();
    fs::remove_file(cwd.join("payload.inc")).unwrap();
    fs::rename(cwd.join("bundle"), cwd.join("new")).unwrap();
    let out = run(&cwd, &["exec", "new"]);
    assert_eq!(out.status, stock.status, "{out:?}");
    assert_eq!(out.stdout, stock.stdout);
    assert_eq!(out.stderr, b"phpc_native_0 native\n");
    fs::write(cwd.join("new/entry.vm.php"), "<?php exit(88);").unwrap();
    rejected(run(&cwd, &["exec", "new"]), "checksum mismatch");
}

#[test]
fn opaque_entry_and_dynamic_include_keep_zend_semantics() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    let code = b"<?php set_error_handler(function($level, $msg){echo 'handler:', $msg;}); require __DIR__.'/dynamic.inc'; echo '\xff';";
    fs::write(cwd.join("app.php"), code).unwrap();
    fs::write(
        cwd.join("dynamic.inc"),
        "<?php class A { private function __invoke() {} }",
    )
    .unwrap();
    let stock = Command::new("php")
        .current_dir(&cwd)
        .args(["-n", "app.php"])
        .output()
        .unwrap();
    assert!(stock.stdout.starts_with(b"handler:") && stock.stdout.ends_with(b"\xff"));
    let packed = run(&cwd, &["pack", "--local", "app.php", "bundle"]);
    assert!(packed.status.success(), "{packed:?}");
    for result in [
        run(&cwd, &["run", "app.php"]),
        run(&cwd, &["exec", "bundle"]),
    ] {
        assert_eq!(result.status, stock.status, "{result:?}");
        assert_eq!(result.stdout, stock.stdout);
        assert_eq!(result.stderr, stock.stderr);
    }
}

#[test]
fn vm_exposes_only_its_loader_and_opcache_in_addition_to_stock_modules() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    let script = "<?php echo json_encode([get_loaded_extensions(), get_loaded_extensions(true)]);";
    fs::write(cwd.join("inventory.php"), script).unwrap();
    let stock = Command::new("php")
        .current_dir(cwd)
        .args(["-n", "inventory.php"])
        .output()
        .unwrap();
    let inventory = |output: Output| {
        assert!(
            output.status.success() && output.stderr.is_empty(),
            "{output:?}"
        );
        let mut lists: [Vec<String>; 2] = serde_json::from_slice(&output.stdout).unwrap();
        for list in &mut lists {
            list.sort();
        }
        lists
    };
    let mut expected = inventory(stock);
    expected[0].extend(["phpc".to_owned(), "Zend OPcache".to_owned()]);
    expected[1].push("Zend OPcache".to_owned());
    for list in &mut expected {
        list.sort();
    }
    let pack = run(cwd, &["pack", "--files", "inventory.php", "bundle"]);
    assert!(pack.status.success(), "{pack:?}");
    fs::remove_file(cwd.join("inventory.php")).unwrap();
    fs::rename(cwd.join("bundle"), cwd.join("deployed")).unwrap();
    assert_eq!(inventory(run(cwd, &["exec", "deployed"])), expected);
}

#[test]
fn invalid_dependency_is_eager_as_a_module_and_catchable_as_an_asset() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path().canonicalize().unwrap();
    let src = cwd.join("source");
    fs::create_dir(&src).unwrap();
    fs::write(
        src.join("bad.inc"),
        include_bytes!("../compatibility/files/resources/invalid.inc"),
    )
    .unwrap();
    fs::write(
        src.join("app.php"),
        r#"<?php
file_put_contents("entered", "yes");
try {
    if ($argc > 1) require __DIR__ . '/bad.inc';
    echo "skipped\n";
} catch (ParseError $e) {
    echo basename($e->getFile()), ':', $e->getLine(), "\n";
} finally {
    fwrite(STDERR, "cleanup\n");
}
exit(19);
"#,
    )
    .unwrap();
    let stock = |entry: &str, args: &[&str]| {
        Command::new("php")
            .current_dir(&cwd)
            .arg("-n")
            .arg(src.join(entry))
            .args(args)
            .output()
            .unwrap()
    };
    let diagnostic = stock("bad.inc", &[]);
    assert_eq!(diagnostic.status.code(), Some(255));
    assert!(!diagnostic.stdout.is_empty());
    for layout in ["--local", "--files"] {
        let packed = run(
            &cwd,
            &["pack", layout, "source/app.php", "bundle", "bad.inc"],
        );
        assert_eq!(packed, diagnostic);
        assert!(!cwd.join("entered").exists());
        assert!(!cwd.join("bundle").exists());
    }
    let skip = stock("app.php", &[]);
    let load = stock("app.php", &["load"]);
    assert_eq!(skip.stdout, b"skipped\n");
    assert_eq!(load.stdout, b"bad.inc:2\n");
    for expected in [&skip, &load] {
        assert_eq!(expected.status.code(), Some(19));
        assert_eq!(expected.stderr, b"cleanup\n");
    }
    fs::remove_file(cwd.join("entered")).unwrap();
    let packed = run(
        &cwd,
        &[
            "pack",
            "--files",
            "source/app.php",
            "bundle",
            "--asset",
            "bad.inc",
        ],
    );
    assert!(packed.status.success(), "{packed:?}");
    fs::remove_dir_all(&src).unwrap();
    fs::rename(cwd.join("bundle"), cwd.join("moved")).unwrap();
    assert_eq!(run(&cwd, &["exec", "moved"]), skip);
    assert_eq!(run(&cwd, &["exec", "moved", "load"]), load);
    fs::remove_file(cwd.join("entered")).unwrap();
    // Even the skipped dependency must be verified before running the entry.
    fs::write(cwd.join("moved/files/bad.inc"), "<?php echo 42;").unwrap();
    rejected(run(&cwd, &["exec", "moved"]), "checksum mismatch");
    assert!(!cwd.join("entered").exists());
}

#[test]
fn moved_virtual_filenames_keep_their_own_lengths_without_readable_source() {
    let dir = tempfile::tempdir().unwrap();
    let cwd = dir.path();
    let src = cwd.join("src");
    fs::create_dir(&src).unwrap();
    fs::write(
        src.join("subject.inc"),
        include_bytes!("../compatibility/files/resources/subject.inc"),
    )
    .unwrap();
    fs::write(
        src.join("app.php"),
        r#"<?php
require __DIR__.'/subject.inc';
try {
    json_decode('{', true, 512, JSON_THROW_ON_ERROR);
} catch (JsonException $error) {
    var_dump($error->getFile());
}
$file = (new ReflectionClass(Subject::class))->getFileName();
var_dump($file, @file_get_contents($file), @file_get_contents(__FILE__));
"#,
    )
    .unwrap();
    let pack = run(cwd, &["pack", "src/app.php", "bundle", "subject.inc"]);
    assert!(pack.status.success(), "{pack:?}");
    fs::rename(cwd.join("bundle"), cwd.join("moved")).unwrap();
    fs::remove_dir_all(src).unwrap();
    let out = run(cwd, &["exec", "moved"]);
    assert!(out.status.success() && out.stderr.is_empty(), "{out:?}");
    assert_eq!(out.stdout, b"string(17) \"/__phpc__/app.php\"\nstring(21) \"/__phpc__/subject.inc\"\nbool(false)\nbool(false)\n");
}

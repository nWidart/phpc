use std::fs;
use std::path::Path;
use std::process::{Command, Output};

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

// Helpers with at most three parameters get a frameless entry on PHP 8.4.
// total() has four and keeps the ordinary internal call.
const LIBRARY: &str = r#"<?php
declare(strict_types=1);
function add(int $a, int $b): int { return $a + $b; }
function mask(int $a, int $b): int { return $a & $b; }
function total(int $a, int $b, int $c, int $d): int
{
    $s = $a + $b;
    $s = $s + $c;
    return $s + $d;
}
final class Meter
{
    private int $base = 5;
    public function read(int $x): int
    {
        return $this->base + $x;
    }
    public static function twice(int $x): int
    {
        return $x * 2;
    }
}
function show(callable $call): void
{
    try {
        var_dump($call());
    } catch (TypeError $e) {
        echo get_class($e), ': ', $e->getMessage(), ' @', $e->getLine(), "\n";
        echo $e->getTraceAsString(), "\n";
    }
}
$meter = new Meter;
$value = 4;
$ref = &$value;
$name = 'add';
show(fn () => add(2, 3));
show(fn () => add(PHP_INT_MAX, 1));
show(fn () => add('2', 3));
show(fn () => mask(6, 3));
show(fn () => mask(4, 3));
show(fn () => total(1, 2, 3, 4));
show(fn () => total(PHP_INT_MAX, 1, 0, 0));
show(fn () => $meter->read(1));
show(fn () => $meter->read(PHP_INT_MAX));
show(fn () => Meter::twice(21));
show(fn () => Meter::twice(PHP_INT_MAX));
show(fn () => add($ref, $value));
show(fn () => $name(b: 2, a: 7));
show(fn () => call_user_func('mask', 7, 5));
show(fn () => array_map('add', [1, 2], [10, 20]));
show(fn () => (new ReflectionFunction('add'))->invoke(8, 9));
require __DIR__ . '/loose.php';
"#;

// Not compiled: no strict_types, so the callee coerces these arguments.
const LOOSE: &str = r#"<?php
show(fn () => add('2', 3));
show(fn () => add(1.0, 3));
show(fn () => Meter::twice('8'));
show(fn () => add('x', 3));
"#;

const TRACE: &str = "phpc_native_0 native
phpc_native_0 fallback
phpc_native_1 native
phpc_native_1 native
phpc_native_2 native
phpc_native_2 fallback
phpc_native_3 native
phpc_native_3 fallback
phpc_native_4 native
phpc_native_4 fallback
phpc_native_0 native
phpc_native_0 native
phpc_native_1 native
phpc_native_0 native
phpc_native_0 native
phpc_native_0 native
phpc_native_0 native
phpc_native_0 native
phpc_native_4 native
";

// Cache and optimize the fixture even though it was written just now.
const OPCACHE: [&str; 6] = [
    "-d",
    "zend_extension=opcache",
    "-d",
    "opcache.enable_cli=1",
    "-d",
    "opcache.file_update_protection=0",
];

fn php(dir: &Path, args: &[&str]) -> Output {
    Command::new("php")
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .arg("-n")
        .args(args)
        .output()
        .unwrap()
}

fn opcache_loads(dir: &Path) -> bool {
    let probe = php(
        dir,
        &[
            "-d",
            "zend_extension=opcache",
            "-d",
            "opcache.enable_cli=1",
            "-r",
            "exit(function_exists('opcache_get_status') ? 0 : 1);",
        ],
    );
    probe.status.success() && probe.stderr.is_empty()
}

#[test]
fn frameless_and_ordinary_entries_match_stock_php() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    let out = dir.join("out");
    fs::write(dir.join("main.php"), LIBRARY).unwrap();
    fs::write(dir.join("loose.php"), LOOSE).unwrap();
    // Measure the native entry itself: keep one-line wrappers native.
    let build = Command::new(PHPC)
        .env("PHPC_COST_MODEL", "0")
        .arg("build")
        .arg(dir.join("main.php"))
        .arg(&out)
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    fs::write(out.join("loose.php"), LOOSE).unwrap();

    let stock = php(dir, &["main.php"]);
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let stock = String::from_utf8(stock.stdout).unwrap();
    assert!(stock.contains("int(0)\n") && stock.contains("must be of type int, string given"));

    let mut modes = vec![vec![]];
    if opcache_loads(dir) {
        modes.push(OPCACHE.to_vec());
    }
    for mode in modes {
        let mut args = mode.clone();
        args.extend(["-d", "extension=out/native.so", "out/main.php"]);
        let run = php(dir, &args);
        assert!(run.status.success(), "{mode:?}: {run:?}");
        let stdout = String::from_utf8(run.stdout).unwrap();
        assert_eq!(stdout.replace("/out/", "/"), stock, "{mode:?}");
        assert_eq!(String::from_utf8(run.stderr).unwrap(), TRACE, "{mode:?}");
    }
}

#[test]
fn wrappers_call_helpers_with_up_to_three_parameters_without_a_frame() {
    let tmp = tempfile::tempdir().unwrap();
    let dir = tmp.path();
    if !opcache_loads(dir) {
        eprintln!("skipped: OPcache cannot load");
        return;
    }
    let version = php(dir, &["-r", "echo PHP_VERSION_ID;"]);
    let version: u32 = String::from_utf8(version.stdout).unwrap().parse().unwrap();
    fs::write(dir.join("main.php"), LIBRARY).unwrap();
    let out = dir.join("out");
    // Measure the native entry itself: keep one-line wrappers native.
    let build = Command::new(PHPC)
        .env("PHPC_COST_MODEL", "0")
        .arg("build")
        .arg(dir.join("main.php"))
        .arg(&out)
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    fs::write(out.join("loose.php"), LOOSE).unwrap();
    // Dump the optimized opcodes of each compiled function.
    let dump = Command::new("php")
        .current_dir(dir)
        .args(["-n", "-d", "extension=out/native.so"])
        .args(OPCACHE)
        .args(["-d", "opcache.opt_debug_level=0x20000", "out/main.php"])
        .output()
        .unwrap();
    assert!(dump.status.success(), "{dump:?}");
    let dump = String::from_utf8(dump.stderr).unwrap();
    let body = |name: &str| {
        let start = dump
            .find(&format!("\n{name}:\n"))
            .unwrap_or_else(|| panic!("{name} in {dump}"));
        let rest = &dump[start + 1..];
        rest[..rest.find("\n\n").unwrap_or(rest.len())].to_owned()
    };
    for (name, frameless) in [
        ("add", "FRAMELESS_ICALL_2"),
        ("mask", "FRAMELESS_ICALL_2"),
        ("Meter::read", "FRAMELESS_ICALL_1"),
        ("Meter::twice", "FRAMELESS_ICALL_1"),
    ] {
        let code = body(name);
        if version >= 80400 {
            assert!(
                code.contains(frameless) && !code.contains("INIT_FCALL"),
                "{code}"
            );
        } else {
            assert!(code.contains("INIT_FCALL"), "{code}");
        }
    }
    let code = body("total");
    assert!(
        code.contains("INIT_FCALL") && !code.contains("FRAMELESS"),
        "{code}"
    );
}

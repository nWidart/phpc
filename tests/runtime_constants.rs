use std::fs;
use std::process::Command;

const NATIVE: &str = "phpc_native_0 native\n";
const FALLBACK: &str = "phpc_native_0 fallback\n";

const LOOKUP: &str = r#"<?php declare(strict_types=1);
function lookup(string $name): int { return \constant($name); }
"#;

const MAP: &str = r#"<?php declare(strict_types=1);
namespace Tables;

class Example {
    public const T_MAP_A = 12;
    public const T_MAP_B = 13;
    public const T_MAP_ALIAS = 14;
    public const T_MAP_TEXT = 'text';
    protected const T_MAP_PROTECTED = 42;
    private const T_MAP_PRIVATE = 43;

    public function build(array $names): array {
        $out = [];
        foreach ($names as $name) {
            if ($name[0] === 'T') {
                $out[\constant($name)] = constant(static::class . '::' . $name);
            }
        }
        return $out;
    }
}

class Child extends Example {
    public const T_MAP_A = 99;
}

define('T_MAP_A', 3);
define('T_MAP_B', -5);
define('T_MAP_ALIAS', 3);
define('T_MAP_TEXT', 8);
define('T_MAP_PROTECTED', 9);
define('T_MAP_PRIVATE', 10);
define('T_MAP_ONLY_GLOBAL', 11);
"#;

fn compare(source: &str, trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("main.php"), source).unwrap();
    let stock = Command::new("php")
        .current_dir(dir.path())
        .args(["-n", "main.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let run = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(dir.path())
        .env("PHPC_TRACE", "1")
        .args(["run", "main.php"])
        .output()
        .unwrap();
    assert_eq!(run.status, stock.status, "{run:?}");
    assert_eq!(run.stdout, stock.stdout);
    assert_eq!(String::from_utf8(run.stderr).unwrap(), trace);
}

#[test]
fn lookup_observes_late_definitions_and_replays_non_integer_results() {
    let calls = r#"
define('REPLAY_TEXT', '15');
define('REPLAY_NULL', null);
foreach (['PHP_INT_MAX', 'LATE_NUMBER', 'LATE_NUMBER', 'REPLAY_TEXT', 'REPLAY_NULL',
          '', "LATE_NUMBER\0suffix", 'PHP_INT_MIN'] as $name) {
    try { var_dump(lookup($name)); }
    catch (Throwable $e) {
        var_dump($e::class, $e->getMessage(), $e->getLine());
        if ($name === 'LATE_NUMBER') { define('LATE_NUMBER', -17); }
    }
}
"#;
    compare(
        &format!("{LOOKUP}{calls}"),
        &format!("{NATIVE}{FALLBACK}{NATIVE}{}{NATIVE}", FALLBACK.repeat(4)),
    );
}

#[test]
fn class_qualified_input_leaves_autoload_and_exceptions_to_php() {
    let calls = r#"
spl_autoload_register(function ($class) {
    echo 'load ', $class, "\n";
    if ($class === 'Deferred') { class Deferred { public const CODE = 99; } }
    else { throw new RuntimeException('missing ' . $class); }
});
foreach (['Deferred::CODE', 'Absent::CODE', 'PHP_VERSION_ID'] as $name) {
    try { var_dump(lookup($name)); }
    catch (Throwable $e) { var_dump($e::class, $e->getMessage(), $e->getLine()); }
}
"#;
    compare(&format!("{LOOKUP}{calls}"), &(FALLBACK.repeat(2) + NATIVE));
}

#[test]
fn maps_recheck_the_called_class_and_keep_duplicate_key_order() {
    let calls = r#"
$base = new Example;
$child = new Child;
$names = ['T_MAP_A', '+', 'T_MAP_B'];
var_dump($base->build($names), $child->build($names), $base->build($names));
var_dump($child->build(['T_MAP_A', 'T_MAP_B', 'T_MAP_ALIAS']));
var_dump($child->build([]));
"#;
    compare(&format!("{MAP}{calls}"), &NATIVE.repeat(5));
}

#[test]
fn partially_built_maps_replay_private_missing_and_non_integer_constants() {
    let calls = r#"
$base = new Example;
foreach (['T_MAP_PROTECTED', 'T_MAP_PRIVATE', 'T_MAP_TEXT', 'T_MAP_ONLY_GLOBAL',
          'T_MAP_MISSING', 'T_MAP_B'] as $second) {
    try { var_dump($base->build(['T_MAP_A', $second])); }
    catch (\Throwable $e) { var_dump($e::class, $e->getMessage(), $e->getLine()); }
}
"#;
    compare(&format!("{MAP}{calls}"), &(FALLBACK.repeat(5) + NATIVE));
}

#[test]
fn invalid_name_offsets_and_references_replay_once_then_recover() {
    let calls = r#"
set_error_handler(function ($level, $message, $file, $line) {
    var_dump($level, $message, basename($file), $line);
    return true;
});
$base = new Example;
$ref = 'T_MAP_A';
foreach ([['T_MAP_B', &$ref], ['T_MAP_B', ''], ['T_MAP_B', 12],
          ['T_MAP_B', "T_MAP_A\0suffix"], ['T_MAP_A']] as $names) {
    try { var_dump($base->build($names)); }
    catch (\Throwable $e) { var_dump($e::class, $e->getMessage(), $e->getLine()); }
}
var_dump($ref);
"#;
    compare(&format!("{MAP}{calls}"), &(FALLBACK.repeat(4) + NATIVE));
}

#[test]
fn namespaced_constant_override_runs_once_per_matching_name() {
    let calls = r#"
function constant($name) { echo 'custom ', $name, "\n"; return -7; }
var_dump((new Child)->build(['T_MAP_A', '+', 'T_MAP_B']));
"#;
    compare(&format!("{MAP}{calls}"), FALLBACK);
}

#[test]
fn disabled_builtin_preserves_the_user_replacement_in_reusable_builds() {
    let dir = tempfile::tempdir().unwrap();
    fs::write(
        dir.path().join("entry.php"),
        format!("{LOOKUP}var_dump(lookup('PHP_VERSION_ID'));\n"),
    )
    .unwrap();
    fs::write(
        dir.path().join("call.php"),
        r#"<?php
function constant($name) { echo "replacement ", $name, "\n"; return 42; }
require $argv[1];
"#,
    )
    .unwrap();
    let build = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .current_dir(dir.path())
        .args(["build", "entry.php", "out"])
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    let run = |entry: &str, flags: &[&str]| {
        Command::new("php")
            .current_dir(dir.path())
            .env("PHPC_TRACE", "1")
            .args(["-n", "-d", "disable_functions=constant"])
            .args(flags)
            .args(["call.php", entry])
            .output()
            .unwrap()
    };
    let stock = run("entry.php", &[]);
    let native = run("out/main.php", &["-d", "extension=out/native.so"]);
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    assert_eq!(native.stdout, stock.stdout);
    assert_eq!(native.status, stock.status);
    assert_eq!(native.stderr, FALLBACK.as_bytes());
}

#[test]
fn function_imports_and_indirect_names_stay_in_zend() {
    compare(
        r#"<?php declare(strict_types=1);
namespace Demo;
use function Demo\local as constant;
function local($x) { echo "import ", $x, "\n"; return 77; }
function lookup(string $x): int { return constant($x); }
function dynamic(string $x): int { $callback = 'constant'; return $callback($x); }
var_dump(lookup('PHP_INT_MAX'), dynamic('PHP_INT_MAX'));
"#,
        "",
    );
}

#[test]
fn deprecated_class_constant_reports_at_the_original_read() {
    let source = r#"<?php declare(strict_types=1);
class Flags {
    #[\Deprecated]
    public const OLD = 7;
    public const NEW_VALUE = 8;
    public function read(string $name): int {
        return \constant(static::class . '::' . $name);
    }
}
set_error_handler(function ($severity, $message, $file, $line) { var_dump($message, $line); });
$f = new Flags;
var_dump($f->read('OLD'), $f->read('NEW_VALUE'));
"#;
    let version = Command::new("php")
        .args(["-n", "-r", "echo PHP_VERSION_ID;"])
        .output()
        .unwrap();
    let version: u32 = String::from_utf8(version.stdout).unwrap().parse().unwrap();
    let first = if version >= 80400 { FALLBACK } else { NATIVE };
    compare(source, &format!("{first}{NATIVE}"));
}

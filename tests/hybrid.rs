use std::fs;
use std::path::Path;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn compare(source: &str, expected_trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("input.php");
    fs::write(&script, source).unwrap();
    compare_run(dir.path(), &["input.php"], 0, expected_trace);
}

fn compare_run(cwd: &Path, args: &[&str], exit: i32, expected_trace: &str) {
    let baseline = Command::new("php")
        .current_dir(cwd)
        .arg("-n")
        .args(args)
        .output()
        .unwrap();
    assert_eq!(baseline.status.code(), Some(exit), "{baseline:?}");
    assert!(baseline.stderr.is_empty(), "{baseline:?}");
    let result = Command::new(PHPC)
        .current_dir(cwd)
        .env("PHPC_TRACE", "1")
        .arg("run")
        .args(args)
        .output()
        .unwrap();
    assert_eq!(result.status, baseline.status, "{result:?}");
    assert_eq!(
        String::from_utf8(result.stdout).unwrap(),
        String::from_utf8(baseline.stdout).unwrap()
    );
    assert_eq!(String::from_utf8(result.stderr).unwrap(), expected_trace);
}

#[test]
fn entry_identity_and_lines_survive_native_dispatch_and_fallback() {
    compare(
        r#"<?php
declare(strict_types=1);
function add(int $x, int $y): int {
    return $x
        + $y;
}
$f = new ReflectionFunction('add');
var_dump(__FILE__, __DIR__, __LINE__, $argv[0], $_SERVER['SCRIPT_FILENAME'],
    get_included_files(), $f->getFileName(), $f->getStartLine(), $f->getEndLine());
echo add(40, 2), PHP_EOL;
try {
    add(PHP_INT_MAX, 1);
} catch (TypeError $e) {
    var_dump($e->getFile(), $e->getLine(), $e->getTraceAsString());
}
"#,
        "phpc_native_0 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn includes_resolve_from_the_entry_and_caller_in_both_modes() {
    let dir = tempfile::tempdir().unwrap();
    let app = dir.path().join("app with spaces");
    let cwd = dir.path().join("caller");
    fs::create_dir_all(app.join("lib")).unwrap();
    fs::create_dir(&cwd).unwrap();
    fs::write(cwd.join("choice.php"), "<?php echo 'caller';").unwrap();
    fs::write(app.join("choice.php"), "<?php echo 'app';").unwrap();
    fs::write(app.join("lib/leaf.php"), "<?php echo __FILE__;").unwrap();
    fs::write(
        app.join("lib/sibling.php"),
        r#"<?php
var_dump(__FILE__, __DIR__, __LINE__, add(40, 2));
require 'leaf.php';
"#,
    )
    .unwrap();
    for (header, trace) in [
        ("declare(strict_types=1);", "phpc_native_0 native\n"),
        ("", ""),
    ] {
        let source = format!(
            r#"<?php
{header}
function add(int $x, int $y): int {{ return $x + $y; }}
var_dump(__FILE__, __DIR__, __LINE__, getcwd(), $argv);
require_once __FILE__;
require 'lib/sibling.php';
include 'choice.php';
include './choice.php';
require __DIR__ . '/choice.php';
var_dump(get_included_files());
exit(17);
"#
        );
        let script = app.join("start.php");
        fs::write(&script, &source).unwrap();
        compare_run(
            &cwd,
            &["../app with spaces/start.php", "--flag", "two words"],
            17,
            trace,
        );
        assert_eq!(fs::read_to_string(script).unwrap(), source);
    }
}

#[test]
fn embedded_payload_keeps_original_byte_offset_in_zend() {
    compare(
        r#"<?php
declare(strict_types=1);
function add(int $x, int $y): int { return $x + $y; }
var_dump(add(40, 2), __COMPILER_HALT_OFFSET__,
    substr(file_get_contents(__FILE__), __COMPILER_HALT_OFFSET__));
__halt_compiler();payload"#,
        "",
    );
}

#[test]
fn dynamic_dispatch_and_overflow() {
    compare(
        include_str!("../examples/demo.php"),
        "phpc_native_0 native\nphpc_native_1 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn operand_order_named_arguments_and_limits() {
    compare(
        r#"<?php
declare(strict_types=1);
// Byte positions should survive UTF-8 comments like naïve.
function reverse(int $x, int $y): int { return $y - $x; }
function square(int $x, int $unused): int { return $x * $x; }
var_dump(reverse(y: 15, x: 8), square(-8, 3));
foreach ([['reverse', 1, PHP_INT_MIN], ['square', PHP_INT_MAX, 0]] as [$f, $x, $y]) {
    try { var_dump($f($x, $y)); } catch (TypeError $e) { echo $e->getMessage(); }
}
"#,
        "phpc_native_0 native\nphpc_native_1 native\nphpc_native_0 fallback\nphpc_native_1 fallback\n",
    );
}

#[test]
fn unsupported_functions_and_non_strict_files_stay_in_zend() {
    for source in [
        "<?php function f(int $a, int $b): int {return $a+$b;} echo f('2', 4);",
        "<?php declare(strict_types=1); function f(int $a,int $b): int { return $a / $b; } echo f(8,2);",
        "<?php declare(strict_types=1); class C { function f(int $a,int $b): int {return $a+$b;} } echo (new C)->f(6,7);",
    ] {
        compare(source, "");
    }
}

#[test]
fn reusable_build_and_no_overwrite() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("input.php");
    let out = dir.path().join("build");
    let demo = include_str!("../examples/demo.php");
    fs::write(&script, format!("{demo}\necho __FILE__, PHP_EOL;")).unwrap();
    let mut build = Command::new(PHPC);
    build.arg("build").arg(&script).arg(&out);
    let result = build.output().unwrap();
    assert!(result.status.success(), "{result:?}");
    assert!(!build.output().unwrap().status.success());
    fs::remove_file(script).unwrap();
    let moved = dir.path().join("moved");
    fs::rename(&out, &moved).unwrap();
    let entry = moved.join("main.php").canonicalize().unwrap();
    for (fn_name, answer) in [("multiply", "42"), ("add", "13")] {
        let run = Command::new("php")
            .current_dir(&moved)
            .args([
                "-n",
                "-d",
                &format!("extension={}", moved.join("native.so").display()),
                "main.php",
                fn_name,
            ])
            .env("PHPC_TRACE", "1")
            .output()
            .unwrap();
        assert!(run.status.success(), "{run:?}");
        let stdout = String::from_utf8(run.stdout).unwrap();
        assert!(stdout.contains(&format!("Dynamic call: {answer}\n")));
        assert_eq!(stdout.lines().last(), entry.to_str());
        assert!(String::from_utf8(run.stderr).unwrap().contains(" native\n"));
    }
}

#[test]
fn syntax_error_rejected_before_output() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("broken.php");
    fs::write(&script, "<?php function {").unwrap();
    let out = dir.path().join("out");
    let result = Command::new(PHPC)
        .arg("build")
        .arg(&script)
        .arg(&out)
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(!out.exists());
}

#[test]
fn application_owns_global_helper_names_even_in_includes() {
    compare(
        "<?php declare(strict_types=1); function PHPC_NATIVE_0(int $a,int $b): int {return$a+$b;} echo phpc_native_0(4,5);",
        "phpc_native_0 native\n",
    );
    let dir = tempfile::tempdir().unwrap();
    fs::write(
        dir.path().join("entry.php"),
        r#"<?php
declare(strict_types=1);
function add(int $x, int $y): int { return $x + $y; }
$name = 'phpc_' . 'native_0';
var_dump(function_exists($name), is_callable($name));
require __DIR__ . '/legacy.php';
var_dump(add(40,2), $name(40,2));
"#,
    )
    .unwrap();
    fs::write(
        dir.path().join("legacy.php"),
        "<?php function PHPC_NATIVE_0($x,$y) { return $x-$y; }",
    )
    .unwrap();
    compare_run(dir.path(), &["entry.php"], 0, "phpc_native_0 native\n");
}

#[test]
fn namespaced_functions_keep_dynamic_binding_and_boundaries() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Acme\Math;
function diff(int $x, int $y): int {return$y-$x;}
function times(int $x, int $y): int {return $x*$y;}
function add(int $x, int $y): int {return $x+$y;}
$f = __NAMESPACE__ . '\\diff';
var_dump($f(x: 0, y: PHP_INT_MIN), times(PHP_INT_MIN,1), add(PHP_INT_MAX,0));
foreach (['diff', 'times', 'add'] as $name) {
    $r = new \ReflectionFunction(__NAMESPACE__ . '\\' . $name);
    try {
        $r->invokeArgs(match ($name) {
            'diff' => [1,PHP_INT_MIN], 'times' => [PHP_INT_MIN,-1], 'add' => [PHP_INT_MIN,-1],
        });
    } catch (\TypeError $e) {
        var_dump($r->getName(), $e->getMessage(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        "phpc_native_0 native\nphpc_native_1 native\nphpc_native_2 native\nphpc_native_0 fallback\nphpc_native_1 fallback\nphpc_native_2 fallback\n",
    );
    compare(
        r#"<?php
declare(strict_types=1);
namespace Math {
    function square(int $x, int $y): int {return $y*$y;}
}
namespace Other {
    function square(int $x, int $y): int {return $x*$x;}
    var_dump(square(4, 5), \Math\square(4, 5));
}
"#,
        "phpc_native_0 native\n",
    );
    compare(
        r#"<?php
declare(strict_types=1);
namespace {
    function sum(int $a, int $b): int {return $a+$b;}
    echo sum(1,2);
}
"#,
        "phpc_native_0 native\n",
    );
}

#[test]
fn inspect_reports_original_bytes_without_executing_or_skipping_statements() {
    let dir = tempfile::tempdir().unwrap();
    let source = r#"<?php
declare(strict_types=1);
namespace Démo;
// naïve
function rev(int $a, int $b): int {return$b /* order */
    - $a;}
throw new \Exception('never run');
function later(int $a, int $b): int {return $a+$b;}
"#;
    let script = dir.path().join("inspect.php");
    fs::write(&script, source).unwrap();
    let result = Command::new(PHPC)
        .arg("inspect")
        .arg(&script)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    let start = source.find("$b /*").unwrap();
    let end = source.find(";}").unwrap();
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&result.stdout).unwrap(),
        serde_json::json!([{
            "function": "Démo\\rev", "line": 5, "operation": "checked_sub",
            "operands": ["$b","$a"], "trace": "phpc_native_0",
            "on_overflow": {"zend_bytes": [start,end]},
        }])
    );
}

#[test]
fn run_reports_parser_errors_and_scanner_warnings_once_on_the_original_file() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("input.php");
    for (source, status) in [
        ("<?php\n$x = 08;", 255),
        ("<?php\nfunction {", 255),
        (r#"<?php echo "\542";"#, 0),
    ] {
        fs::write(&script, source).unwrap();
        compare_run(dir.path(), &["input.php"], status, "");
    }
}

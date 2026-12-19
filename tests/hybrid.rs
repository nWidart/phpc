use std::fs;
use std::path::Path;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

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
    let result = phpc()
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
    ] {
        compare(source, "");
    }
    // Implicit public visibility has the same body eligibility as explicit public.
    compare(
        "<?php declare(strict_types=1); class C { function f(int $a,int $b): int {return $a+$b;} } echo (new C)->f(6,7);",
        "phpc_native_0 native\n",
    );
}

#[test]
fn reusable_build_and_no_overwrite() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("input.php");
    let out = dir.path().join("build");
    let demo = include_str!("../examples/demo.php");
    fs::write(&script, format!("{demo}\necho __FILE__, PHP_EOL;")).unwrap();
    let mut build = phpc();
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
    let result = phpc().arg("build").arg(&script).arg(&out).output().unwrap();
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
fn inspect_reports_original_bytes_on_both_sides_of_an_unexecuted_throw() {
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
    let result = phpc().arg("inspect").arg(&script).output().unwrap();
    assert!(result.status.success(), "{result:?}");
    let start = source.find("$b /*").unwrap();
    let end = source.find(";}").unwrap();
    let later = source.find("$a+$b").unwrap();
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&result.stdout).unwrap(),
        serde_json::json!([{
            "function": "Démo\\rev", "line": 5, "operation": "checked_sub",
            "operands": ["$b","$a"], "trace": "phpc_native_0",
            "on_overflow": {"zend_bytes": [start,end]},
        }, {
            "function": "Démo\\later", "line": 8, "operation": "checked_add",
            "operands": ["$a","$b"], "trace": "phpc_native_1",
            "on_overflow": {"zend_bytes": [later,later + 5]},
        }])
    );
}

#[test]
fn forward_calls_across_return_preserve_binding_and_overflow_frames() {
    compare(
        r#"<?php
declare(strict_types=1);
function invokeLater(int $x): int { return later($x, 2); }
var_dump(invokeLater(3), later(y: 4, x: 5));
try { invokeLater(PHP_INT_MAX); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString()); }
return;
function later(int $x, int $y): int { return $x * $y; }
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn nested_functions_and_methods_are_never_callees_for_later_code() {
    compare(
        r#"<?php
declare(strict_types=1);
function install(): void {
    $s = 'text';
    echo "}$s { {$s}";
    function nested(int $x): int { return $x + 1; }
}
$make = function () {
    function inner(int $x): int { return $x * 3; }
    return new class {
        public function method(int $x): int { return $x + 4; }
    };
};
if (false) { function missing(int $x): int { return $x + 5; } }
function caller(int $x): int { return missing($x); }
try { caller(1); } catch (Error $e) { echo $e->getMessage(); }
install();
var_dump($make()->method(1), nested(1), inner(1), kept(1));
function kept(int $x): int { return $x + 2; }
"#,
        "phpc_native_0 native\n",
    );
}

#[test]
fn alternative_control_bodies_do_not_escape_to_top_level() {
    compare(
        r#"<?php
declare(strict_types=1);
IF (strlen(")") > (0 ? 1 : 0)):
    foreach ([1] as $i):
        echo $i;
        function inEach(int $x): int { return $x + 1; }
    endforeach;
    function inIf(int $x): int { return $x + 2; }
elseif (false):
    function absent(int $x): int { return $x + 3; }
endif;
for ($i = 0; $i < 1; ++$i):
    echo $i;
    function inFor(int $x): int { return $x + 4; }
endfor;
while ($i-- > 0):
    echo $i;
    function inWhile(int $x): int { return $x + 5; }
endwhile;
switch (1):
case 1:
    echo 1;
    function inSwitch(int $x): int { return $x + 6; }
endswitch;
function outside(int $x): int { return ($x + 1) * 2; }
var_dump(inEach(1), inIf(2), inFor(3), inWhile(4), inSwitch(5), outside(6));
"#,
        "phpc_native_0 native\n",
    );
}

#[test]
fn imports_cannot_redirect_native_arithmetic_or_enable_inlining_across_a_gap() {
    compare(
        r#"<?php
declare(strict_types=1);
function inc(int $x): int { return $x + 1; }
use function max as IntDiv;
function aliased(int $x): int { return intdiv($x, 2); }
function direct(int $x): int { return \intdiv($x, 2); }
function indirect(int $x): int { return inc($x); }
var_dump(aliased(9), direct(9), indirect(9));
"#,
        "phpc_native_1 native\nphpc_native_0 native\n",
    );
}

#[test]
fn discovery_stops_at_namespace_boundaries_and_php_close_tags() {
    for source in [
        r#"<?php declare(strict_types=1);
namespace One {
    echo 1;
    function plus(int $x): int { return $x + 1; }
}
namespace Two {
    function plus(int $x): int { return $x + 2; }
    var_dump(plus(1), \One\plus(1));
}"#,
        r#"<?php declare(strict_types=1);
namespace One;
echo 1;
function plus(int $x): int { return $x + 1; }
namespace Two;
function plus(int $x): int { return $x + 2; }
var_dump(plus(1), \One\plus(1));"#,
        r#"<?php declare(strict_types=1);
echo 1;
function plus(int $x): int { return $x + 1; }
?>HTML<?php
function other(int $x): int { return $x + 2; }
var_dump(plus(1), other(1));"#,
    ] {
        compare(source, "phpc_native_0 native\n");
    }
}

#[test]
fn ticks_even_in_uncalled_methods_can_change_later_code() {
    compare(
        r#"<?php declare(strict_types=1);
final class C { public function neverCalled() { declare(ticks=1); } }
function later(int $x): int { $a = $x + 1; $b = $a + 2; return $b + 3; }
$count = 0;
register_tick_function(function () use (&$count) { ++$count; });
var_dump(later(1), $count);
"#,
        "",
    );
}

#[test]
fn opt_in_skip_report_explains_declarations_without_changing_inspect_stdout() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("inspect.php");
    fs::write(
        &script,
        r#"<?php declare(strict_types=1);
namespace First;
use function Foo\{sum, product};
$closure = function () {};
function &ref(int $x): int { return $x; }
function loud(int $x): int { echo $x; return $x + 1; }
if (false) { function hidden(int $x): int { return $x + 1; } }
function callHidden(int $x): int { return hidden($x); }
#[Marker] function marked(int $x): int { return $x + 1; }
function accepted(int $x): int { return $x + 1; }
namespace Second;
function accepted(int $x): int { return $x * 2; }
"#,
    )
    .unwrap();
    let mut inspect = phpc();
    inspect
        .arg("inspect")
        .arg(&script)
        .env_remove("PHPC_INSPECT_SKIPS");
    let plain = inspect.output().unwrap();
    assert!(
        plain.status.success() && plain.stderr.is_empty(),
        "{plain:?}"
    );
    let selected: Vec<serde_json::Value> = serde_json::from_slice(&plain.stdout).unwrap();
    assert_eq!(selected.len(), 1);
    assert_eq!(selected[0]["function"], r"First\accepted");
    let detailed = inspect.env("PHPC_INSPECT_SKIPS", "1").output().unwrap();
    assert!(detailed.status.success(), "{detailed:?}");
    assert_eq!(plain.stdout, detailed.stdout);
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&detailed.stderr).unwrap(),
        serde_json::json!([
            {"function":"ref","line":5,"reason":"unsupported_signature"},
            {"function":"loud","line":6,"reason":"unsupported_body"},
            {"function":"hidden","line":7,"reason":"nested_scope"},
            {"function":"callHidden","line":8,"reason":"unresolved_call"},
            {"function":"marked","line":9,"reason":"unsupported_context"},
            {"function":"accepted","line":12,"reason":"namespace_boundary"}
        ])
    );
    for (header, reason) in [
        ("", "unsupported_header"),
        (
            "declare(strict_types=1); declare(ticks=1);",
            "declare_directive",
        ),
    ] {
        fs::write(
            &script,
            format!("<?php {header} function f(int $x): int {{return $x+1;}}"),
        )
        .unwrap();
        let skipped = inspect.output().unwrap();
        assert!(skipped.status.success(), "{skipped:?}");
        assert_eq!(skipped.stdout, b"[]\n");
        assert_eq!(
            serde_json::from_slice::<serde_json::Value>(&skipped.stderr).unwrap(),
            serde_json::json!([{"function":"f", "line":1, "reason":reason}])
        );
    }
}

#[test]
fn order_example_with_setup_before_declarations_keeps_the_caller_in_php() {
    let source = include_str!("../examples/loops.php").replace(
        "declare(strict_types=1);",
        "declare(strict_types=1); $argv[1] = '3';",
    );
    // Three normal lines, then the first and overflowing second line of
    // the example's second order. The PHP loop calls each line separately.
    compare(
        &source,
        &("phpc_native_0 native\n".repeat(4) + "phpc_native_0 fallback\n"),
    );
}

#[test]
fn late_foreach_replays_the_whole_body_when_a_row_is_not_an_integer() {
    compare(
        r#"<?php declare(strict_types=1);
namespace Billing;
function rows(string $s): array { return json_decode($s, true, flags: JSON_THROW_ON_ERROR); }
foreach (['[{"cents":12},{"cents":30}]', '[{"cents":12},{"cents":"30"}]'] as $json) {
    echo total(rows($json)), PHP_EOL;
}
function total(array $lines): int {
    $sum = 0;
    foreach ($lines as $line) { $sum += $line['cents']; }
    return $sum;
}
"#,
        "phpc_native_0 native\nphpc_native_0 fallback\n",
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

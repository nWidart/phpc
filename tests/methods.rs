use std::fs;
use std::process::Command;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(PHPC);
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

fn inspect(source: &str) -> Vec<serde_json::Value> {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("entry.php");
    fs::write(&script, source).unwrap();
    let result = phpc().arg("inspect").arg(script).output().unwrap();
    assert!(result.status.success(), "{result:?}");
    serde_json::from_slice(&result.stdout).unwrap()
}

fn compare(source: &str, trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("entry.php"), source).unwrap();
    let stock = Command::new("php")
        .current_dir(dir.path())
        .args(["-n", "entry.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let run = phpc()
        .current_dir(dir.path())
        .env("PHPC_TRACE", "1")
        .args(["run", "entry.php"])
        .output()
        .unwrap();
    assert_eq!(run.status, stock.status, "{run:?}");
    assert_eq!(
        String::from_utf8(run.stdout).unwrap(),
        String::from_utf8(stock.stdout).unwrap()
    );
    assert_eq!(String::from_utf8(run.stderr).unwrap(), trace);
}

#[test]
fn pricing_keeps_php_dispatch_type_checks_and_overflow_frames() {
    let source = r#"<?php
declare(strict_types=1);
namespace App\Services;
final class Pricing {
    public function total(int $unit, int $quantity): int {
        return $unit * $quantity;
    }
}
$pricing = new Pricing;
$call = [$pricing, 'total'];
var_dump($call(quantity: 3, unit: 14));
$r = new \ReflectionMethod($pricing, 'total');
var_dump($r->getStartLine(), $r->getEndLine(), $r->invoke($pricing, '6', 7));
foreach (['6', PHP_INT_MAX] as $unit) {
    try { var_dump($pricing->total($unit, 2)); }
    catch (\TypeError $e) { var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString()); }
}
"#;
    let kernels = inspect(source);
    assert_eq!(kernels.len(), 1);
    assert_eq!(kernels[0]["function"], r"App\Services\Pricing::total");
    assert_eq!(kernels[0]["operation"], "checked_mul");
    assert_eq!(kernels[0]["line"], 5);
    compare(
        source,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn controller_skips_dynamic_members_and_nested_declarations() {
    let source = r#"<?php
declare(strict_types=1);
namespace App\Http\Controllers;
use Foo\Bar;
final class QuoteController {
    public function __invoke(int $x): int {
        $text = "}$x";
        $more = "{$x} public function fake(int \$x): int { return \$x + 1; }";
        $factory = function () {
            return new class {
                public function inner(int $x): int { return $x + 1; }
            };
        };
        return $this->adjust($factory()->inner($x));
    }
    public function adjust(int $amount): int { return $amount + 99; }
    public function noisy(int $x): int { echo $x; return $x + 1; }
}
$c = new QuoteController;
var_dump($c(1), $c->noisy(2));
try { $c->adjust(PHP_INT_MAX); }
catch (\TypeError $e) { var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString()); }
"#;
    let kernels = inspect(source);
    assert_eq!(kernels.len(), 1);
    assert_eq!(
        kernels[0]["function"],
        r"App\Http\Controllers\QuoteController::adjust"
    );
    assert_eq!(kernels[0]["operation"], "checked_region");
    compare(source, "phpc_native_0 native\nphpc_native_0 fallback\n");
}

#[test]
fn methods_do_not_inherit_free_function_or_builtin_resolution() {
    let source = r#"<?php
declare(strict_types=1);
namespace App;
function twice(int $x): int { return $x * 2; }
use function App\twice as intdiv;
final class Example {
    public function earlier(int $x): int { return twice($x); }
    public function shadowed(int $x): int { return intdiv($x, 2); }
    public function __invoke(int $x): int { return $x + 3; }
    public function property(int $x): int { return $this->n + $x; }
    public function ref(int &$x): int { return $x + 1; }
    public function effect(int $x): int { $GLOBALS['x'] = $x; return $x + 1; }
    public function rows(array $xs): int { $t = 0; foreach ($xs as $v) { $t += $v['x']; } return $t; }
    public function local(int $x): int { $y = $x + 1; if ($y > 5) { $y *= 3; } return $y; }
}
function later(int $x): int { return $x + 1; }
$c = new Example;
var_dump($c->earlier(6), $c->shadowed(8), $c(3), $c->effect(4), $GLOBALS['x'], $c->local(5), later(1));
"#;
    let kernels = inspect(source);
    assert_eq!(kernels.len(), 3);
    assert_eq!(kernels[0]["function"], r"App\twice");
    assert_eq!(kernels[1]["function"], r"App\Example::local");
    assert_eq!(kernels[2]["function"], r"App\later");
    compare(
        source,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_1 native\nphpc_native_2 native\n",
    );
}

#[test]
fn strict_top_level_classes_can_follow_statements() {
    for prefix in [
        "<?php ",
        "<?php declare(strict_types=1); echo 1; ",
        "<?php declare(strict_types=1); $factory = function () {}; ",
    ] {
        let source = format!(
            "{prefix}final class C {{ public function f(int $x): int {{ return $x + 1; }} }}"
        );
        assert_eq!(
            inspect(&source).len(),
            usize::from(prefix.contains("strict_types"))
        );
    }
    assert_eq!(inspect("<?php declare(strict_types=1); class C { public function f(int $x): int { return $x + 1; } }").len(), 1);
}

#[test]
fn global_classes_keep_distinct_names_and_respect_imported_intdiv() {
    let source = r#"<?php
declare(strict_types=1);
use function max as intdiv;
final class A {
    public function maximum(int $x, int $y): int { return intdiv($x, $y); }
    public function compute(int $x): int { return $x + 1; }
    public function other(int $x): int { return $x * 2; }
}
final class B {
    public function compute(int $x): int { return $x - 1; }
}
$a = new A;
var_dump($a->maximum(8, 2), $a->compute(2), $a->other(4), (new B)->compute(3));
"#;
    let kernels = inspect(source);
    assert_eq!(kernels.len(), 3);
    assert_eq!(kernels[0]["function"], "A::compute");
    assert_eq!(kernels[1]["function"], "A::other");
    assert_eq!(kernels[2]["function"], "B::compute");
    compare(
        source,
        "phpc_native_0 native\nphpc_native_1 native\nphpc_native_2 native\n",
    );
}

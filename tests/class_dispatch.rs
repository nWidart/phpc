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

fn compare(source: &str, weak: Option<&str>, methods: &[&str], trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("entry.php"), source).unwrap();
    if let Some(caller) = weak {
        fs::write(dir.path().join("weak.php"), caller).unwrap();
    }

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

    let inspect = phpc()
        .current_dir(dir.path())
        .args(["inspect", "entry.php"])
        .output()
        .unwrap();
    assert!(inspect.status.success(), "{inspect:?}");
    let kernels: Vec<serde_json::Value> = serde_json::from_slice(&inspect.stdout).unwrap();
    let names: Vec<_> = kernels
        .iter()
        .map(|k| k["function"].as_str().unwrap())
        .collect();
    assert_eq!(
        String::from_utf8(run.stderr).unwrap(),
        trace,
        "selected {names:?}"
    );
    assert_eq!(names, methods);
}

#[test]
fn zend_selects_overrides_inherited_bodies_and_late_static_targets() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Shop;
use Shop\BaseRate as Rate;
use Shop\Pricing as Contract;

interface Pricing {
    public function quote(int $n): int;
}
class BaseRate {
    public function quote(int $n): int { return $n + 1; }
    public static function scale(int $n): int { return $n * 2; }
    public function inherited(int $n): int { return $n - 1; }
    public static function viaStatic(int $n): int { return static::scale($n); }
}
$base = new BaseRate;
class Discount extends Rate implements Contract {
    public function quote(int $n): int { return $n - 3; }
    public static function scale(int $n): int { return $n * 5; }
}
$child = new Discount;
foreach ([$base, $child] as $rate) {
    \var_dump($rate->quote(10), $rate::viaStatic(10));
}
\var_dump($child->inherited(10));
$method = new \ReflectionMethod(Rate::class, 'quote');
\var_dump($method->getDeclaringClass()->getName(), $method->invoke($child, 10));
"#,
        None,
        &[
            r"Shop\BaseRate::quote",
            r"Shop\BaseRate::scale",
            r"Shop\BaseRate::inherited",
            r"Shop\Discount::quote",
            r"Shop\Discount::scale",
        ],
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\n",
            "phpc_native_3 native\nphpc_native_4 native\n",
            "phpc_native_2 native\nphpc_native_0 native\n",
        ),
    );
}

#[test]
fn final_class_after_statements_keeps_caller_types_and_overflow_frame() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace App\Billing {
    $unit = 7;
    final class Invoice {
        public static function total(int $unit, int $count): int {
            return $unit * $count;
        }
        public function change(int $paid, int $due): int { return $paid - $due; }
    }
    $invoice = new Invoice;
    \var_dump(Invoice::total(count: 3, unit: $unit), $invoice->change(due: 21, paid: 30));
    $method = new \ReflectionMethod(Invoice::class, 'total');
    \var_dump($method->isStatic(), $method->getStartLine(), $method->getEndLine(),
        $method->invoke(null, 4, 6));
    foreach (['7', \PHP_INT_MAX] as $value) {
        try {
            Invoice::total($value, 2);
            throw new \Exception('expected a type error');
        } catch (\TypeError $e) {
            \var_dump($e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
        }
    }
    require __DIR__ . '/weak.php';
}
namespace Other {
    final class Invoice {
        public static function total(int $unit, int $count): int { return $unit + $count; }
    }
    \var_dump(Invoice::total(7, 3));
}
"#,
        Some(
            r#"<?php
\var_dump(\App\Billing\Invoice::total(count: '2', unit: '8'),
    $invoice->change(due: '16', paid: '20'));
"#,
        ),
        &[
            r"App\Billing\Invoice::total",
            r"App\Billing\Invoice::change",
        ],
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\nphpc_native_0 native\n",
            "phpc_native_0 fallback\n",
            "phpc_native_0 native\nphpc_native_1 native\n",
        ),
    );
}

#[test]
fn zend_checks_visibility_before_entering_final_and_static_methods() {
    compare(
        r#"<?php
declare(strict_types=1);
class Meter {
    final public function read(int $n): int { return $n + 10; }
    protected function offset(int $n): int { return $n - 2; }
    private static function double(int $n): int { return $n * 2; }
    private function adjust(int $n): int { return $n + 3; }
    final protected static function scale(int $n): int { return $n * 5; }
    public function sample(int $n): int {
        return self::double($n) + $this->adjust($n);
    }
}
class Sensor extends Meter {
    public function sample(int $n): int {
        return parent::sample($n) + $this->offset($n) + self::scale($n);
    }
}
$s = new Sensor;
\var_dump($s->read(6), $s->sample(6));
foreach (['offset', 'double', 'adjust', 'scale'] as $name) {
    try { $s->$name(6); }
    catch (\Error $e) { \var_dump($e->getMessage()); }
}
"#,
        None,
        &[
            "Meter::read",
            "Meter::offset",
            "Meter::double",
            "Meter::adjust",
            "Meter::scale",
        ],
        concat!(
            "phpc_native_0 native\nphpc_native_2 native\nphpc_native_3 native\n",
            "phpc_native_1 native\nphpc_native_4 native\n",
        ),
    );
}

#[test]
fn dynamic_effectful_reference_magic_trait_and_anonymous_methods_stay_in_zend() {
    compare(
        r#"<?php
declare(strict_types=1);
final class Counter {
    private int $step = 3;
    public function next(int $n): int { return $this->step + $n; }
    public function effect(int $n): int { echo $n, "\n"; return $n + 2; }
    public function ref(int &$n): int { return $n + 3; }
    public function __invoke(int $n): int { return $n + 4; }
    public function plain(int $n): int { return $n + 5; }
}
trait Offset {
    public function shift(int $n): int { return $n + 6; }
}
class Adjuster { use Offset; }
$anon = new class {
    public static function scale(int $n): int { return $n * 7; }
    public function shift(int $n): int { return $n + 8; }
};
$c = new Counter;
$n = 10;
\var_dump($c->next($n), $c->effect($n), $c->ref($n), $c($n),
    (new Adjuster)->shift($n), $anon::scale($n), $anon->shift($n), $c->plain($n));
"#,
        None,
        &["Counter::next", "Counter::plain"],
        "phpc_native_0 native\nphpc_native_1 native\n",
    );
}

#[test]
fn forward_method_chain_fuses_getters_but_respects_overrides() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Shop;
class Price {
    public function total(int $count): int {
        $sum = 0;
        for ($i = 0; $i < $count; ++$i) {
            $sum += $this->LINE($i & 15);
        }
        return $sum;
    }
    private function line(int $x): int { return $this->rate() * $x; }
    public function rate(): int { return $this->amount; }
    public int $amount = 7;
}
class Discount extends Price {
    public function rate(): int { echo "discount\n"; return 2; }
}
$p = new Price;
var_dump($p->rate(), $p->total(5));
$p->amount = 11;
var_dump($p->total(6), (new Discount)->total(3));
unset($p->amount);
var_dump($p->total(0));
try { $p->total(2); } catch (\Error $e) {
    var_dump($e->getMessage(), $e->getLine(), array_column($e->getTrace(), "function"));
}
"#,
        None,
        &[r"Shop\Price::total"],
        concat!(
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_0 native\nphpc_native_0 fallback\n"
        ),
    );
}

#[test]
fn arithmetic_calls_remap_exits_and_guard_the_receiver_even_without_properties() {
    compare(
        r#"<?php
declare(strict_types=1);
class A {
    protected function part(int $x, int $y): int {
        if ($x < 0) { return $y - $x; }
        return $x + $y;
    }
    public function pair(int $x, int $y): int {
        return $this->part($x, $y) - $this->part($y, $x);
    }
}
class B extends A {
    protected function part(int $x, int $y): int { echo "$x/$y\n"; return $x; }
}
$a = new A;
var_dump($a->pair(-4, 9), (new B)->pair(1, 7));
try { $a->pair(PHP_INT_MAX, 1); } catch (TypeError $e) {
    var_dump($e->getMessage(), $e->getLine(), array_column($e->getTrace(), "function"));
}
"#,
        None,
        &["A::part", "A::pair"],
        concat!(
            "phpc_native_1 native\nphpc_native_1 fallback\n",
            "phpc_native_1 fallback\nphpc_native_0 fallback\n"
        ),
    );
}

#[test]
fn ignored_arguments_and_hooks_replay_in_php_order() {
    compare(
        r#"<?php
declare(strict_types=1);
class C {
    public int $x = 5;
    public function get(int $unused): int { return $this->x; }
    public function __get(string $key): int { echo "magic\n"; return 4; }
    public function total(int $n): int {
        $sum = 0;
        for ($i = 0; $i < $n; ++$i) { $sum += $this->get($i + 9223372036854775807); }
        return $sum;
    }
}
$c = new C;
var_dump($c->total(1));
try { $c->total(2); } catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
unset($c->x);
var_dump($c->total(1));
"#,
        None,
        &["C::total"],
        "phpc_native_0 native\nphpc_native_0 fallback\nphpc_native_0 fallback\n",
    );
}

#[test]
fn reject_method_cycles_dynamic_targets_effects_and_other_classes() {
    compare(
        r#"<?php
declare(strict_types=1);
class First {
    public int $n = 8;
    public function get(): int { return $this->n; }
}
class Second {
    public function get(): int { echo "effect\n"; return 2; }
    public function total(int $n): int { return $this->get() + $this->get() + $n; }
    public function recur(int $n): int {
        if ($n < 1) { return $n; }
        return $this->recur($n - 1) + $this->get();
    }
    public function dynamic(string $method): int { return $this->$method() + $this->$method(); }
    public function missing(int $n): int { return $this->other() + $this->other() + $n; }
    public function __call(string $name, array $args): int { echo "missing\n"; return 5; }
}
$s = new Second;
var_dump((new First)->get(), $s->total(3), $s->recur(3), $s->dynamic("get"), $s->missing(1));
"#,
        None,
        &[],
        "",
    );
}

#[test]
fn inline_only_helpers_keep_zend_entry_points_and_report_fused_calls() {
    let dir = tempfile::tempdir().unwrap();
    let source = dir.path().join("entry.php");
    fs::write(
        &source,
        r#"<?php
declare(strict_types=1);
class Meter {
    public function __construct(private int $scale) {}
    public function factor(): int { return $this->scale; }
    public function line(int $x): int { return $this->factor() * $x; }
    public function pair(int $x): int { return $this->line($x) + $this->line($x + 1); }
}
$m = new Meter(2);
var_dump($m->factor(), $m->line(3), $m->pair(1));
"#,
    )
    .unwrap();
    let inspection = phpc()
        .env("PHPC_INSPECT_SKIPS", "1")
        .arg("inspect")
        .arg(&source)
        .output()
        .unwrap();
    assert!(inspection.status.success());
    let skipped: Vec<serde_json::Value> = serde_json::from_slice(&inspection.stderr).unwrap();
    let helpers: Vec<_> = skipped
        .iter()
        .filter(|row| row["reason"] == "inline_only")
        .map(|row| row["function"].as_str().unwrap())
        .collect();
    assert_eq!(helpers, ["factor", "line"]);
    let run = phpc()
        .env("PHPC_ANALYSIS", "1")
        .arg("run")
        .arg(&source)
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    let analysis: serde_json::Value = serde_json::from_slice(&run.stderr).unwrap();
    assert_eq!(analysis["function"], "Meter::pair");
    assert_eq!(analysis["effects"]["inlined_methods"], 4);
    assert_eq!(analysis["effects"]["reads_properties"], true);
    assert_eq!(run.stdout, b"int(2)\nint(6)\nint(6)\n");
}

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
fn reads_current_fields_for_each_receiver_and_both_branches() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Billing;
class Rate {
    public int $unit = 7;
    protected int $threshold = 3;
    private int $discount = 2;

    public function unit(): int { return $this->unit; }
    public function total(int $count): int {
        $price = $this->unit * $count;
        if ($count >= $this->threshold) {
            $price -= $this->discount;
        }
        return $price;
    }
}
$a = new Rate;
$b = new Rate;
var_dump($a->unit(), $a->total(2));
$a->unit = 11;
var_dump($a->unit(), $a->total(3), $b->total(3));
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 native\n",
    );
}

#[test]
fn final_class_reads_readonly_and_promoted_fields_with_named_arguments() {
    compare(
        r#"<?php
declare(strict_types=1);
final class Invoice {
    public readonly int $fee;
    public function __construct(private int $unit, int $fee) {
        $this->fee = $fee;
    }
    public function balance(int $count, int $paid): int {
        return $this->unit * $count + $this->fee - $paid;
    }
}
$invoice = new Invoice(13, 5);
var_dump($invoice->balance(paid: 9, count: 4));
try { $invoice->balance('4', 9); }
catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
"#,
        "phpc_native_0 native\n",
    );
}

#[test]
fn zend_selects_override_but_base_body_on_subclass_replays() {
    compare(
        r#"<?php
declare(strict_types=1);
class Meter {
    private int $offset = 7;
    public function read(int $n): int { return $this->offset + $n; }
    public function inherited(int $n): int { return $this->offset - $n; }
}
class Sensor extends Meter {
    private int $offset = 31;
    public function read(int $n): int { return $this->offset * $n; }
}
$meter = new Meter;
$sensor = new Sensor;
foreach ([$meter, $sensor] as $device) {
    var_dump($device->read(3), $device->inherited(3));
}
$base = new ReflectionMethod(Meter::class, 'read');
var_dump($base->invoke($sensor, 3));
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_1 native\n",
            "phpc_native_2 native\nphpc_native_1 fallback\n",
            "phpc_native_0 fallback\n",
        ),
    );
}

#[test]
fn uninitialized_unset_and_overflow_replay_at_original_lines() {
    compare(
        r#"<?php
declare(strict_types=1);
class Counter {
    public int $value;
    public function add(int $n): int {
        $sum = $this->value + $n;
        return $sum;
    }
}
$c = new Counter;
foreach (['uninitialized', 'initialized', 'unset', 'overflow', 'restored'] as $state) {
    if ($state === 'initialized') { $c->value = 4; }
    if ($state === 'unset') { unset($c->value); }
    if ($state === 'overflow') { $c->value = PHP_INT_MAX; }
    if ($state === 'restored') { $c->value = -3; }
    try { var_dump($c->add(1)); }
    catch (Error $e) {
        var_dump($e::class, $e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        concat!(
            "phpc_native_0 fallback\nphpc_native_0 native\n",
            "phpc_native_0 fallback\nphpc_native_0 fallback\nphpc_native_0 native\n",
        ),
    );
}

#[test]
fn reference_in_second_field_replays_and_tracks_alias_mutations() {
    compare(
        r#"<?php
declare(strict_types=1);
class Pair {
    public int $left = 10;
    public int $right = 3;
    public function difference(): int { return $this->left - $this->right; }
}
$p = new Pair;
var_dump($p->difference());
$alias =& $p->right;
var_dump($p->difference());
$alias = 15;
var_dump($p->difference(), $p->right);
"#,
        "phpc_native_0 native\nphpc_native_0 fallback\nphpc_native_0 fallback\n",
    );
}

#[test]
fn unset_field_runs_magic_get_once_per_original_read() {
    compare(
        r#"<?php
declare(strict_types=1);
class Meter {
    public int $value = 12;
    public int $reads = 0;
    public function __get(string $name): int {
        echo $name, "\n";
        return ++$this->reads;
    }
    public function sum(): int { return $this->value + $this->value; }
}
$m = new Meter;
var_dump($m->sum());
unset($m->value);
var_dump($m->sum(), $m->reads);
"#,
        "phpc_native_0 native\nphpc_native_0 fallback\n",
    );
}

fn php_at_least_84() -> bool {
    let version = Command::new("php")
        .args(["-n", "-r", "echo PHP_VERSION_ID;"])
        .output()
        .unwrap();
    assert!(version.status.success(), "{version:?}");
    String::from_utf8(version.stdout)
        .unwrap()
        .parse::<u32>()
        .unwrap()
        >= 80400
}

#[test]
fn lazy_ghost_replays_before_initialization_then_reads_natively() {
    if !php_at_least_84() {
        return;
    }
    compare(
        r#"<?php
declare(strict_types=1);
class Price {
    public int $unit = 7;
    public int $tax = 2;
    public function total(int $count): int { return $this->unit * $count; }
}
$r = new ReflectionClass(Price::class);
$initialize = function (Price $price): void {
    echo "initialize\n";
    $price->unit = 19;
};
$p = $r->newLazyGhost($initialize);
var_dump($r->isUninitializedLazyObject($p), $p->total(2));
var_dump($r->isUninitializedLazyObject($p), $p->total(3));

// The unit slot is already an integer, but tax keeps the receiver lazy.
$other = $r->newLazyGhost($initialize);
$r->getProperty('unit')->skipLazyInitialization($other);
var_dump($other->total(5), $r->isUninitializedLazyObject($other));
"#,
        "phpc_native_0 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn hooked_read_replays_even_with_an_initialized_backing_slot() {
    if !php_at_least_84() {
        return;
    }
    compare(
        r#"<?php
declare(strict_types=1);
class Meter {
    public int $reads = 0;
    public int $value = 10 {
        get { return $this->value + ++$this->reads; }
    }
    public function read(int $n): int { return $this->value * $n; }
}
$m = new Meter;
var_dump($m->read(2), $m->read(3), $m->reads);
"#,
        "phpc_native_0 fallback\nphpc_native_0 fallback\n",
    );
}

#[test]
fn writes_static_property_access_and_arbitrary_calls_stay_in_zend() {
    compare(
        r#"<?php
declare(strict_types=1);
class Counter {
    public int $value = 3;
    public static int $step = 5;
    public function bump(int $n): int {
        $this->value += $n;
        return $this->value;
    }
    public function next(int $n): int { return $this->value + self::$step * $n; }
    public function adjusted(int $n): int { return adjust($this->value) + $n; }
    public function plain(int $n): int { return $n + 1; }
}
function adjust(int $value): int {
    echo "adjust\n";
    return $value * 2;
}
$c = new Counter;
var_dump($c->bump(4), $c->value, $c->next(2), $c->adjusted(3), $c->plain(8));
"#,
        "phpc_native_0 native\n",
    );
}

#[test]
fn guarded_reads_are_path_sensitive_and_require_a_declared_integer() {
    compare(
        r#"<?php
declare(strict_types=1);
class Cart {
    public function quote(int $quantity): int {
        if ($quantity === 0) { return 0; }
        return $this->price * $quantity;
    }
    private int $price;
    public mixed $mixed = 10;
    public ?int $optional = 20;
    public function unresolved(int $n): int { return $this->mixed + $n; }
    public function optional(int $n): int { return $this->optional + $n; }
    public function computed(string $key): int { return $this->$key + 1; }
    public function callback(): Closure { return fn(int $q): int => $this->mixed * $q; }
}
$c = new Cart;
var_dump($c->quote(0), $c->unresolved(2), $c->optional(3),
    $c->computed('mixed'), ($c->callback())(4));
try { $c->quote(1); } catch (Error $e) { echo $e->getMessage(), "\n"; }
"#,
        "phpc_native_0 native\nphpc_native_0 fallback\n",
    );
}

#[test]
fn initialized_proxy_never_reads_its_own_stale_slot() {
    if !php_at_least_84() {
        return;
    }
    compare(
        r#"<?php
declare(strict_types=1);
class Balance {
    public int $value = 7;
    public function current(): int { return $this->value + 1; }
}
$real = new Balance;
$real->value = 42;
$r = new ReflectionClass(Balance::class);
$p = $r->newLazyProxy(static function () use ($real) { echo "init\n"; return $real; });
var_dump($p->current());
$real->value = 91;
var_dump($p->current(), $real->current());
"#,
        "phpc_native_0 fallback\nphpc_native_0 fallback\nphpc_native_0 native\n",
    );
}

#[test]
fn loops_read_on_first_use_and_discard_values_between_invocations() {
    compare(
        r#"<?php
declare(strict_types=1);
class Meter {
    public int $base = 1;
    public int $surcharge;
    public function total(int $count): int {
        $value = 0;
        for ($i = 0; $i < $count; ++$i) {
            $value += $this->base;
            if ($i >= 3) { $value += $this->surcharge; }
        }
        return $value;
    }
}
$m = new Meter;
var_dump($m->total(0), $m->total(3));
try { $m->total(4); } catch (Error $e) { echo $e->getMessage(), "\n"; }
$m->surcharge = 10;
var_dump($m->total(5));
$m->base = 4;
$m->surcharge = 20;
var_dump($m->total(8));
$m->surcharge = PHP_INT_MAX;
try { $m->total(4); } catch (TypeError $e) { var_dump($e->getMessage(), $e->getLine()); }
$ref =& $m->surcharge;
$ref = 10;
var_dump($m->total(2), $m->total(7));
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_0 native\nphpc_native_0 fallback\n",
        ),
    );
}

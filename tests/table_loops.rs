use std::fs;
use std::process::Command;

const NATIVE: &str = "phpc_native_0 native\n";
const FALLBACK: &str = "phpc_native_0 fallback\n";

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

const MAP: &str = r#"<?php declare(strict_types=1);
namespace Tables;

class Dictionary {
    public const T_MANGO = 3;
    public const T_LIME = 4;
    protected array $names = ['T_MANGO', ':', 'T_LIME'];
    protected array $ids = [10, 11, -1, 13, 14];
    protected int $invalid = -1;

    public function map(): array {
        $tmp = [];
        for ($i = 0; $i < 3; ++$i) { $tmp[$i] = $i; }
        foreach ($this->names as $s) {
            if ($s[0] === 'T') {
                $tmp[\constant($s)] = constant(static::class . '::' . $s);
            }
        }
        $out = [];
        foreach ($tmp as $k => $number) {
            $id = $this->ids[$number];
            if ($id === $this->invalid) { continue; }
            $out[$k] = $id;
        }
        return $out;
    }

    public function replace(array $ids, int $invalid): void {
        $this->ids = $ids;
        $this->invalid = $invalid;
    }
}

class Other extends Dictionary {
    public const T_MANGO = 5;
    protected array $names = ['T_LIME', 'T_MANGO'];
    protected array $ids = [20, 21, 22, 23, 24, 25];
    protected int $invalid = 20;
}

define('T_MANGO', 1);
define('T_LIME', -9);
"#;

#[test]
fn three_loops_observe_inherited_tables_overrides_and_live_edits() {
    let calls = r#"
$a = new Dictionary;
$b = new Other;
$copy = $a->map();
$copy[0] = 77;
var_dump($copy, $b->map(), $a->map());
$b->replace([42, 43, 44, 45, 46, 47], 46);
var_dump($b->map(), $a->map());
"#;
    compare(&format!("{MAP}{calls}"), &NATIVE.repeat(5));
}

#[test]
fn translation_replays_late_missing_keys_and_references_then_recovers() {
    let calls = r#"
set_error_handler(function ($level, $msg, $file, $line) {
    var_dump($level, $msg, basename($file), $line);
    return true;
});
$d = new Dictionary;
$n = 14;
foreach ([[10, 11, -1, 13], [10, 11, -1, 13, &$n],
          [10, 11, -1, 13, '14'], [10, 11, -1, 13, 14]] as $ids) {
    $d->replace($ids, -1);
    var_dump($d->map());
}
var_dump($n);
"#;
    compare(&format!("{MAP}{calls}"), &(FALLBACK.repeat(3) + NATIVE));
}

#[test]
fn property_iteration_checks_initialization_and_reference_storage() {
    compare(
        r#"<?php declare(strict_types=1);
class Bag {
    public array $data;
    public function doubleAll(): array {
        $out = [];
        foreach ($this->data as $k => $x) { $out[$k] = $x * 2; }
        return $out;
    }
}
$b = new Bag;
try { $b->doubleAll(); }
catch (Error $e) { var_dump($e->getMessage(), $e->getLine()); }
$b->data = [7 => 9, '08' => 3];
var_dump($b->doubleAll());
$alias =& $b->data;
$alias['more'] = 4;
var_dump($b->doubleAll(), $alias);
$c = new Bag;
$number = 6;
$c->data = [2, &$number];
var_dump($c->doubleAll(), $number);
$c->data = [];
var_dump($c->doubleAll());
"#,
        &format!("{FALLBACK}{NATIVE}{FALLBACK}{FALLBACK}{NATIVE}"),
    );
}

#[test]
fn sequential_loops_share_only_their_intended_output_and_replay_late_overflow() {
    compare(
        r#"<?php declare(strict_types=1);
class Report {
    protected array $head = [4, 8];
    public array $tail = [];
    public function items(): array {
        $out = [];
        foreach ($this->head as $first) { $out[] = $first + 1; }
        foreach ($this->tail as $last) { $out[] = $last * 2; }
        return $out;
    }
}
$r = new Report;
foreach ([[], [7, 9], [7, PHP_INT_MAX], [2]] as $tail) {
    $r->tail = $tail;
    var_dump($r->items());
}
"#,
        &(NATIVE.repeat(2) + FALLBACK + NATIVE),
    );
}

#[test]
fn redeclared_property_hook_runs_once_even_with_backing_storage() {
    let version = Command::new("php")
        .args(["-n", "-r", "echo PHP_VERSION_ID;"])
        .output()
        .unwrap();
    assert!(version.status.success());
    if String::from_utf8(version.stdout)
        .unwrap()
        .parse::<u32>()
        .unwrap()
        < 80400
    {
        return;
    }
    compare(
        r#"<?php declare(strict_types=1);
class Bag {
    public array $data = [2, 4];
    public function doubleAll(): array {
        $out = [];
        foreach ($this->data as $k => $x) { $out[$k] = $x * 2; }
        return $out;
    }
}
class Hooked extends Bag {
    public array $data = [3, 5] {
        get { echo "read\n"; return array_reverse($this->data); }
    }
}
var_dump((new Bag)->doubleAll(), (new Hooked)->doubleAll(), (new Bag)->doubleAll());
"#,
        &format!("{NATIVE}{FALLBACK}{NATIVE}"),
    );
}

#[test]
fn nested_loops_mutation_aliases_and_observable_effects_stay_in_php() {
    compare(
        r#"<?php declare(strict_types=1);
class Bag {
    public array $data = [2, 4];
    public function nested(): array {
        $out = [];
        foreach ($this->data as $x) {
            foreach ($this->data as $y) { $out[] = $x * $y; }
        }
        return $out;
    }
    public function alias(): array {
        $out = [];
        $copy =& $this->data;
        foreach ($copy as $a) { $out[] = $a * 2; }
        return $out;
    }
    public function mutate(): array {
        $out = [];
        foreach ($this->data as $k => $b) { $this->data[$k] = $b + 1; $out[] = $b; }
        return $out;
    }
    public function logged(): array {
        $out = [];
        foreach ($this->data as $v) { echo $v, "\n"; $out[] = $v * 2; }
        return $out;
    }
}
$b = new Bag;
var_dump($b->nested(), $b->alias(), $b->mutate(), $b->data, $b->logged());
"#,
        "",
    );
}

#[test]
fn continue_refines_only_the_current_row_and_reused_names_change_type() {
    compare(
        r#"<?php declare(strict_types=1);
class Batch {
    public array $data = ['5', 8, [], null, 2];
    public array $extra = [['id' => 6]];
    public function ids(): array {
        $out = [];
        foreach ($this->data as $row) {
            if (!\is_int($row)) { continue; }
            $out[] = $row + 1;
        }
        foreach ($this->extra as $row) { $out[] = $row['id'] * 2; }
        return $out;
    }
}
$b = new Batch;
var_dump($b->ids());
$b->data = [];
var_dump($b->ids());
$b->extra[] = ['id' => PHP_INT_MAX];
var_dump($b->ids());
$b->extra = [];
var_dump($b->ids());
"#,
        &format!("{NATIVE}{NATIVE}{FALLBACK}{NATIVE}"),
    );
}

#[test]
fn literal_constant_writes_replay_missing_values_and_namespaced_ord() {
    let source = r#"<?php declare(strict_types=1);
namespace Example;
class Map {
    public const SYMBOL = 7;
    protected array $values = [1, 2];
    public function make(): array {
        $out = [];
        foreach ($this->values as $v) { $out[] = $v; }
        $out[\FIRST] = static::SYMBOL;
        $out[\SECOND] = ord(';');
        return $out;
    }
}
$m = new Map;
try { $m->make(); }
catch (\Error $e) { var_dump($e->getMessage(), $e->getLine()); }
define('FIRST', 1);
define('SECOND', 42);
var_dump($m->make());
"#;
    compare(source, &format!("{FALLBACK}{NATIVE}"));
    compare(
        &format!("{source}function ord(string $x): int {{ echo $x; return 100; }}"),
        &FALLBACK.repeat(2),
    );
}

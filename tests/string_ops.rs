use std::fs;
use std::process::{Command, Output};
use tempfile::tempdir;
const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn run(cmd: &mut Command) -> Output {
    let output = cmd.output().unwrap();
    assert!(output.status.success(), "{cmd:?}: {output:?}");
    output
}

fn compare(source: &str, trace: &str) {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    fs::write(dir.join("app.php"), source).unwrap();
    let stock = run(Command::new("php").current_dir(dir).args(["-n", "app.php"]));
    assert!(stock.stderr.is_empty(), "{stock:?}");
    let out = run(Command::new(PHPC)
        .current_dir(dir)
        .env("PHPC_TRACE", "1")
        .args(["run", "app.php"]));
    assert_eq!(
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&stock.stdout)
    );
    assert_eq!(String::from_utf8_lossy(&out.stderr), trace);
}

#[test]
fn binary_string_operations_preserve_byte_order_boolean_type_and_empty_needles() {
    compare(
        r#"<?php declare(strict_types=1);
function prefix(string $s, string $p): bool { return str_starts_with($s,$p); }
function suffix(string $s, string $p): bool { return str_ends_with($s,$p); }
function hasPart(string $s, string $p): bool { return str_contains($s,$p); }
function identical(string $s, string $p): bool { return $s === $p; }
function orderOf(string $s, string $p): int { return strcmp($s,$p); }
$all = ["", "0", "00", "abc", "ab", "b", "c", "\0", "a\0b", "\xff", "é", str_repeat('abc', 100)];
foreach ($all as $s) {
    foreach ($all as $p) {
        var_dump(prefix($s,$p),suffix($s,$p),hasPart($s,$p),identical($s,$p),orderOf($s,$p));
    }
}
"#,
        &(0..5)
            .map(|id| format!("phpc_native_{id} native\n"))
            .collect::<String>()
            .repeat(144),
    );
}

#[test]
fn string_guards_and_boolean_precedence_survive_inlining() {
    compare(
        r#"<?php declare(strict_types=1);
function rate(string $s): int {
    if ($s === 'free' || str_starts_with($s, 'v1/') && !str_contains($s, 'private')) { return 0; }
    if ($s !== 'legacy' && str_ends_with($s,'/')) { return 3; }
    return strcmp($s, 'legacy');
}
function charge(int $n, string $kind): int { return $n * rate($kind); }
function allowed(string $kind): bool {
    if (!str_contains($kind, '/')) { return false; }
    return str_starts_with($kind,'v1/') || $kind === '/';
}
foreach (['free','v1/private/','v1/private','v1/public','legacy','/',''] as $s) {
    var_dump(charge(7,$s), allowed($s));
}
"#,
        &"phpc_native_1 native\nphpc_native_2 native\n".repeat(7),
    );
}

#[test]
fn imported_builtins_dynamic_coercion_and_escaped_literals_stay_in_php() {
    compare(
        r#"<?php declare(strict_types=1);
use function Overrides\{str_contains, strcmp};
function checkIt(string $x): bool {return str_contains($x, 'a');}
function cmp(string $x): int {return strcmp($x, 'b');}
function escaped(string $x): bool {return \str_contains($x, "\x61");}
function numeric(string $x): bool {return $x == "0";}
function weak(mixed $x): bool {return \str_starts_with($x, '');}
function explicitCheck(string $x): bool {return \str_ends_with($x, 'a');}
eval('namespace Overrides; function str_contains($s,$p) { echo "called"; return false; } function strcmp($s,$p) {return 19;}');
var_dump(checkIt('a'),cmp('test'),escaped('a'),numeric('00'),weak('s'),explicitCheck('a'));
"#,
        "phpc_native_0 native\n",
    );
}

#[test]
fn disabled_predicates_replay_once_and_honor_short_circuit() {
    let dir = tempdir().unwrap();
    fs::write(
        dir.path().join("entry.php"),
        r#"<?php declare(strict_types=1);
function checkName(string $s): bool {
    return $s === 'yes' || str_contains($s,'needle') && !str_ends_with($s,'!');
}
function score(string $s): int {
    if (str_contains($s,'x')) {return 1;}
    return 0;
}
function doubled(string $s): int {return score($s) * 2;}
var_dump(checkName('yes'),checkName('no'),doubled('next'));
"#,
    )
    .unwrap();
    fs::write(
        dir.path().join("run.php"),
        r#"<?php
function str_contains($s,$needle) {echo "called $s\n"; return false;}
require $argv[1];
"#,
    )
    .unwrap();
    run(Command::new(PHPC)
        .current_dir(dir.path())
        .args(["build", "entry.php", "out"]));
    let invoke = |staged| {
        let mut cmd = Command::new("php");
        cmd.current_dir(dir.path())
            .args(["-n", "-d", "disable_functions=str_contains"]);
        if staged {
            cmd.args(["-d", "extension=out/native.so"])
                .env("PHPC_TRACE", "1");
        }
        run(cmd
            .arg("run.php")
            .arg(if staged { "out/main.php" } else { "entry.php" }))
    };
    let stock = invoke(false);
    let out = invoke(true);
    assert!(stock.stderr.is_empty());
    assert_eq!(stock.stdout, out.stdout);
    assert_eq!(out.stderr,b"phpc_native_0 fallback\nphpc_native_0 fallback\nphpc_native_2 fallback\nphpc_native_1 fallback\n");
}

#[test]
fn scalar_helpers_keep_array_types_and_false_results_at_method_boundaries() {
    compare(
        r#"<?php declare(strict_types=1);
namespace Store;
final class Catalog {
    public function amount(array $prices, string $key): int {
        if (\str_starts_with($key, 'sale-')) { return ($prices[$key] ?? 10) * 2; }
        return $prices[$key] ?? 0;
    }
    public function privateSku(string $sku): bool {
        return \str_contains($sku, '/private/') || $sku === 'locked';
    }
}
$catalog = new Catalog();
var_dump($catalog->amount(['sale-one'=>5], 'sale-one'), $catalog->amount([], 'unknown'));
var_dump($catalog->privateSku('open'), $catalog->privateSku('locked'));
"#,
        "phpc_native_0 native\nphpc_native_0 native\nphpc_native_1 native\nphpc_native_1 native\n",
    );
}

#[test]
fn class_imports_do_not_hide_global_string_builtins() {
    compare(
        r#"<?php declare(strict_types=1);
use Example\Products;
echo "begin\n";
function isProduct(string $path): bool { return str_starts_with($path, '/p/'); }
function byName(string $a, string $b): int { return strcmp($a,$b); }
var_dump(isProduct('/p/test'),byName('blue','green'));
"#,
        "phpc_native_0 native\nphpc_native_1 native\n",
    );
}

#[test]
fn fully_qualified_string_predicates_return_native_booleans() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Search;
$prefix = static function (string $text, string $part): bool { return \str_starts_with($text, $part); };
$contains = fn(string $text, string $part): bool => \str_contains($text, $part);
foreach (["a", "\0b", "c", ""] as $part) {
    var_dump($prefix("a\0b", $part), $contains("a\0b", $part));
}
"#,
        &"phpc_native_0 native\nphpc_native_1 native\n".repeat(4),
    );
}
#[test]
fn no_partial_lowering_of_arrows_or_dynamic_aliases() {
    compare(
        r#"<?php
declare(strict_types=1);
use function str_ends_with as str_starts_with;
$test = fn(string $s): bool => str_starts_with($s, 'a');
$ternary = fn(int $x): int => $x + 1 ? 3 : 4;
$dynamic = fn(int $x): int => $x + 1 + abs($x);
$bit = fn(int $x): int => $x + 1 ^ 7;
var_dump($test('ab'), $ternary(-1), $dynamic(-5), $bit(3));
"#,
        "",
    );
}

#[test]
fn boolean_method_results_cannot_be_substituted_for_integers() {
    compare(
        r#"<?php declare(strict_types=1);
final class Flags {
    public function enabled(string $s): bool { return \str_contains($s, 'a'); }
    public function value(string $s): int {
        if ($this->enabled($s) === 1) { return 7; }
        return $this->enabled($s);
    }
}
try { var_dump((new Flags)->value('a')); } catch (TypeError $e) { echo $e->getMessage(); }
"#,
        "phpc_native_0 native\nphpc_native_0 native\n",
    );
}

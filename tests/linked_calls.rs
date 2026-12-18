use std::fs;
use std::path::Path;
use std::process::{Command, Output};
use tempfile::tempdir;

const PHPC: &str = env!("CARGO_BIN_EXE_phpc");

fn run(cmd: &mut Command) -> Output {
    let output = cmd.output().unwrap();
    assert!(output.status.success(), "{cmd:?}: {output:?}");
    output
}

fn verify(cmd: &mut Command, stock: &Output, trace: &str) {
    assert!(stock.stderr.is_empty(), "{stock:?}");
    let out = run(cmd.env("PHPC_TRACE", "1"));
    assert_eq!(
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&stock.stdout)
    );
    assert_eq!(String::from_utf8_lossy(&out.stderr), trace);
}

fn write(dir: &Path, file: &str, body: &str) {
    let path = dir.join(file);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, body).unwrap();
}

const FEE: &str = r#"<?php declare(strict_types=1);
namespace MathLib;
function fee(int $n): int {
    if ($n < 0) { return 0; }
    return $n * 2;
}
"#;

const MAIN: &str = r#"<?php declare(strict_types=1);
function bill(array $items, ?int $seed): int {
    if ($seed === null) { return 0; }
    $total = $seed;
    foreach ($items as $item) {
        $total += \MathLIB\FEE($item);
    }
    return $total;
}
try { bill([2], 1); } catch (Error $e) { echo $e->getMessage(), "\n"; }
require __DIR__.'/lib/fee.inc';
var_dump(bill([-3,2,4],5), bill([PHP_INT_MAX],null));
try { bill([2, PHP_INT_MAX], 0); }
catch (TypeError $e) {
    var_dump($e->getMessage(), basename($e->getFile()), $e->getLine(),
        array_column($e->getTrace(), 'function'));
}
var_dump(bill([7], 1));
"#;

const TRACE: &str = concat!(
    "phpc_native_0 fallback\n", // not yet required
    "phpc_native_0 native\nphpc_native_0 native\n",
    "phpc_native_0 fallback\nphpc_native_1 native\nphpc_native_1 fallback\n",
    "phpc_native_0 native\n"
);

#[test]
fn loaded_binding_and_error_frames_survive_source_removal() {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    write(dir, "src/main.php", MAIN);
    write(dir, "src/lib/fee.inc", FEE);
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "src/main.php"]));
    run(Command::new(PHPC).current_dir(dir).args([
        "pack",
        "src/main.php",
        "bundle",
        "lib/fee.inc",
    ]));
    let runtime = std::env::var_os("PHPC_EMBED_RUNTIME");
    if runtime.is_some() {
        run(Command::new(PHPC).current_dir(dir).args([
            "standalone",
            "--embedded",
            "--auto-extensions",
            "src/main.php",
            "cli",
            "lib/fee.inc",
        ]));
        fs::rename(dir.join("cli"), dir.join("moved")).unwrap();
    }
    fs::remove_dir_all(dir.join("src")).unwrap();
    verify(
        Command::new(PHPC).current_dir(dir).args(["exec", "bundle"]),
        &stock,
        TRACE,
    );
    if runtime.is_some() {
        verify(
            Command::new(dir.join("moved")).current_dir(dir).env_clear(),
            &stock,
            TRACE,
        );
    }
}

fn packed(main: &str, modules: &[(&str, &str)], trace: &str) {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    write(dir, "src/main.php", main);
    for &(file, body) in modules {
        write(dir, &format!("src/{file}"), body);
    }
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "src/main.php"]));
    run(Command::new(PHPC)
        .current_dir(dir)
        .args(["pack", "src/main.php", "bundle"])
        .args(modules.iter().map(|m| m.0)));
    fs::remove_dir_all(dir.join("src")).unwrap();
    verify(
        Command::new(PHPC).current_dir(dir).args(["exec", "bundle"]),
        &stock,
        trace,
    );
}

#[test]
fn a_different_definition_with_the_same_name_and_line_runs_its_effects() {
    packed(
        r#"<?php declare(strict_types=1);
function adjust(int $n): int { return \MathLib\fee($n) + 2; }
function pair(int $n): int { return adjust($n) + adjust($n); }
require __DIR__.'/other.php';
var_dump(pair(6));
"#,
        &[
            ("fee.php", FEE),
            (
                "other.php",
                r#"<?php declare(strict_types=1);
namespace MathLib;
function fee(int $n): int { echo 'alternate'; return $n - 1; }
"#,
            ),
        ],
        "phpc_native_1 fallback\nphpc_native_0 fallback\nphpc_native_0 fallback\n",
    );
}

#[test]
fn ambiguous_targets_recursion_and_imports_stay_dynamic() {
    packed(
        r#"<?php declare(strict_types=1);
function caller(int $n): int { return \MathLib\fee($n) + 1; }
function first(int $n): int { return \second($n); }
require __DIR__.'/b.php';
require __DIR__.'/cycle.php';
var_dump(caller(4), first(0));
"#,
        &[
            ("a.php", FEE),
            (
                "b.php",
                r#"<?php declare(strict_types=1);
namespace MathLib;
function FEE(int $n): int { return $n - 2; }
"#,
            ),
            (
                "cycle.php",
                r#"<?php declare(strict_types=1);
function second(int $n): int { if ($n === 0) { return 4; } return \first($n - 1); }
"#,
            ),
        ],
        "phpc_native_1 native\n",
    );
    packed(
        r#"<?php declare(strict_types=1);
use function MathLib\fee as different;
require __DIR__.'/fee.php';
function caller(int $n): int { return different($n) + 1; }
var_dump(caller(1));
"#,
        &[("fee.php", FEE)],
        "phpc_native_0 native\n",
    );
}

#[test]
fn composer_method_can_inline_a_loaded_helper_from_a_different_file() {
    let tmp = tempdir().unwrap();
    let dir = tmp.path();
    let root = dir.join("src");
    write(
        &root,
        "composer.json",
        r#"{"autoload":{"files":["lib.php","quote.php"]}}"#,
    );
    for name in [
        "autoload.php",
        "composer/autoload_real.php",
        "composer/autoload_static.php",
        "composer/ClassLoader.php",
    ] {
        write(&root, &format!("vendor/{name}"), "<?php");
    }
    write(&root, "lib.php", FEE);
    write(
        &root,
        "quote.php",
        r#"<?php declare(strict_types=1);
namespace App;
final class Quote {
    public function total(int $unit, int $count): int {
        return \MathLib\fee($unit) * $count;
    }
}
"#,
    );
    write(
        &root,
        "main.php",
        r#"<?php
require __DIR__.'/quote.php';
require __DIR__.'/lib.php';
var_dump((new App\Quote)->total(7,3), (new App\Quote)->total(-1,5));
"#,
    );
    let stock = run(Command::new("php")
        .current_dir(dir)
        .args(["-n", "src/main.php"]));
    let build = run(Command::new(PHPC).current_dir(dir).args([
        "build",
        "--composer",
        "src/main.php",
        "out",
    ]));
    let log = String::from_utf8(build.stdout).unwrap();
    assert!(log.contains("phpc_native_1 App\\Quote::total"), "{log}");
    fs::remove_dir_all(&root).unwrap();
    fs::rename(dir.join("out"), dir.join("moved")).unwrap();
    verify(
        Command::new("php").current_dir(dir).args([
            "-n",
            "-d",
            "extension=moved/native.so",
            "moved/app/main.php",
        ]),
        &stock,
        "phpc_native_1 native\nphpc_native_1 native\n",
    );
}

#[test]
fn newly_eligible_second_definition_cannot_substitute_for_the_original_export() {
    packed(
        r#"<?php declare(strict_types=1);
function bill(int $n): int { return \MathLib\fee($n) + 1; }
require __DIR__.'/b.php';
require __DIR__.'/c.php';
var_dump(bill(8));
"#,
        &[
            ("a.php", FEE),
            (
                "b.php",
                r#"<?php declare(strict_types=1);
namespace MathLib;
function fee(int $n): int { return \triple($n); }
"#,
            ),
            (
                "c.php",
                "<?php declare(strict_types=1); function triple(int $n): int { return $n * 3; }",
            ),
        ],
        "phpc_native_0 fallback\nphpc_native_2 native\n",
    );
}

const TARIFF: &str = r#"<?php declare(strict_types=1);
namespace Shop;
class Tariff {
    public static function line(int $x): int {
        if ($x === 0) { return 1; }
        return $x * 2;
    }
}
"#;

const BASKET: &str = r#"<?php declare(strict_types=1);
namespace App;
use Other\Tariff;
class Basket {
    public static function total(int $n, int $offset): int {
        if ($offset < 0) { return 0; }
        $sum = 0;
        for ($i = 0; $i < $n; ++$i) {
            $sum += \sHOp\Tariff::LINE($offset + $i);
        }
        return $sum;
    }
}
"#;

#[test]
fn static_binding_rechecks_after_autoload_and_replays_the_whole_loop() {
    let source = format!(
        "{BASKET}{}",
        r#"
function loadTariff($class) {
    static $loads = 0;
    echo 'load ', $class, "\n";
    if (++$loads === 1) { throw new \Exception('first load'); }
    require __DIR__.'/tariff.php';
}
spl_autoload_register(__NAMESPACE__ . '\\loadTariff');
foreach ([-1, 0, 0, 0, PHP_INT_MAX, 0] as $offset) {
    try { var_dump(Basket::total(4, $offset)); }
    catch (\Throwable $e) {
        var_dump($e->getMessage(), basename($e->getFile()), $e->getLine(),
            array_column($e->getTrace(), 'function'));
    }
}
"#
    );
    packed(
        &source,
        &[("tariff.php", TARIFF)],
        concat!(
            "phpc_native_0 fallback\n", // skipped call must not trigger the loader
            "phpc_native_0 fallback\n", // loader throws
            "phpc_native_0 fallback\n", // PHP loads the class and executes every line
            "phpc_native_1 native\nphpc_native_1 native\nphpc_native_1 native\nphpc_native_1 native\n",
            "phpc_native_0 native\n",
            "phpc_native_0 fallback\nphpc_native_1 fallback\n",
            "phpc_native_0 native\n"
        ),
    );
}

#[test]
fn alternate_or_inherited_static_definitions_and_aliases_run_their_effects() {
    for declaration in [
        "class Tariff { public static function line(int $x): int { echo 'other'; return 8; } }",
        "class Tariff extends Alternate {}",
        "class_alias(Alternate::class, 'Shop\\Tariff');",
        "class Tariff { private static function line($x) {} public static function __callStatic($m,$a) { echo $m; return 3; } }",
    ] {
        let other = format!("<?php declare(strict_types=1); namespace Shop;
            class Alternate {{ public static function line(int $x): int {{ echo 'alt'; return 7; }} }}
            {declaration}");
        packed(
            &format!("{BASKET} require __DIR__.'/other.php'; var_dump(Basket::total(4,0));"),
            &[("tariff.php", TARIFF), ("other.php", &other)],
            "phpc_native_0 fallback\n",
        );
    }
}

#[test]
fn ambiguous_static_targets_leave_the_loop_in_php() {
    let other = TARIFF.replace("line", "LINE").replace("* 2", "* 3");
    packed(
        &format!("{BASKET} require __DIR__.'/other.php'; var_dump(Basket::total(4,0));"),
        &[("tariff.php", TARIFF), ("other.php", &other)],
        &"phpc_native_0 native\n".repeat(4),
    );
}

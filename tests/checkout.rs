use std::fs;
use std::process::Command;

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

fn compare(source: &str, expected_trace: &str) {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("entry.php"), source).unwrap();
    let stock = Command::new("php")
        .current_dir(dir.path())
        .args(["-n", "entry.php"])
        .output()
        .unwrap();
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}\n{source}"
    );

    let run = phpc()
        .current_dir(dir.path())
        .env("PHPC_TRACE", "1")
        .args(["run", "entry.php"])
        .output()
        .unwrap();
    assert_eq!(run.status, stock.status, "{run:?}\n{source}");
    assert_eq!(
        String::from_utf8(run.stdout).unwrap(),
        String::from_utf8(stock.stdout).unwrap(),
        "{source}"
    );
    assert_eq!(
        String::from_utf8(run.stderr).unwrap(),
        expected_trace,
        "{source}"
    );
}

#[test]
fn comparisons_distinguish_less_equal_and_greater_at_expression_boundaries() {
    compare(
        r#"<?php
declare(strict_types=1);
function flags(int $x, int $y): int {
    $mask = 0;
    if ($x + 1 <   $y * 2) { $mask += 1; }
    if ($x + 1 <=  $y * 2) { $mask += 2; }
    if ($x + 1 >   $y * 2) { $mask += 4; }
    if ($x + 1 >=  $y * 2) { $mask += 8; }
    if ($x + 1 === $y * 2) { $mask += 16; }
    if ($x + 1 !== $y * 2) { $mask += 32; }
    return $mask;
}
var_dump(flags(-4, -1), flags(-3, -1), flags(-2, -1), flags(PHP_INT_MAX, 0));
"#,
        concat!(
            "phpc_native_0 native\nphpc_native_0 native\nphpc_native_0 native\n",
            "phpc_native_0 fallback\n",
        ),
    );
}

#[test]
fn nested_branches_define_the_result_without_evaluating_skipped_expressions() {
    compare(
        r#"<?php
declare(strict_types=1);
function guarded(int $n, int $d): int {
    if ($d === 0) {
        $result = $n;
    } else {
        if (intdiv($n, $d) < 0) {
            $result = intdiv($n, $d);
        } else {
            $result = $n + 1;
        }
    }
    return $result;
}
var_dump(guarded(5, 0), guarded(-7, 2), guarded(7, 2), guarded(PHP_INT_MAX, -1));
"#,
        &"phpc_native_0 native\n".repeat(4),
    );
}

#[test]
fn unqualified_intdiv_can_be_shadowed_in_a_namespace() {
    compare(
        r#"<?php
declare(strict_types=1);
namespace Shop;
function cost(int $x, int $y): int { return intdiv($x, $y); }
function intdiv(int $x, int $y): int { echo "override"; return $x + $y; }
var_dump(cost(7, 0));
"#,
        "",
    );
}

fn compare_checkout(calls: &str, expected_trace: &str) {
    const CHECKOUT: &str = r#"<?php
declare(strict_types=1);
function lineCost(int $qty, int $price, int $pack): int {
    if ($qty < 0) {
        $amount = $qty * $price;
    } else {
        $amount = intdiv($qty * $price, $pack);
    }
    return $amount;
}
function checkout(int $seed, array $items): int {
    $total = $seed;
    foreach ($items as $item) {
        $qty = $item['qty'];
        if ($qty !== 0) {
            $amount = lineCost($qty, $item['unit_price'], $item['pack']);
        } else {
            $amount = 0;
        }
        $total = $total * 2 + $amount;
    }
    return $total;
}
"#;
    compare(&format!("{CHECKOUT}{calls}"), expected_trace);
}

#[test]
fn foreach_inlines_conditional_calls_and_only_reads_taken_branches() {
    // Doubling the accumulator makes iteration order observable. The zero row
    // lacks both other fields and the negative row must skip division by zero.
    compare_checkout(
        r#"
$items = [
    'first' => ['qty' => 3, 'unit_price' => 5, 'pack' => -2],
    10 => ['qty' => 1],
    17 => ['qty' => 0],
    'last' => ['pack' => 0, 'unrelated' => 'skip', 'unit_price' => 4, 'qty' => -2],
];
unset($items[10]);
var_dump(checkout(7, []), checkout(items: $items, seed: 1), $items);
var_dump(checkout(0, [['qty' => 1, 'unit_price' => PHP_INT_MIN, 'pack' => 1]]));
"#,
        "phpc_native_1 native\nphpc_native_1 native\nphpc_native_1 native\n",
    );
}

#[test]
fn late_arithmetic_failure_replays_the_loop_and_reports_original_php_frames() {
    compare_checkout(
        r#"
$first = ['qty' => 3, 'unit_price' => 5, 'pack' => 2];
$cases = [
    [1, 7, 0],
    [1, PHP_INT_MIN, -1],
    [2, PHP_INT_MAX, 2],
    [1, PHP_INT_MAX, 1],
];
foreach ($cases as [$qty, $price, $pack]) {
    try {
        checkout(0, [$first, ['qty' => $qty, 'unit_price' => $price, 'pack' => $pack]]);
        throw new Exception('expected arithmetic or type error');
    } catch (ArithmeticError | TypeError $e) {
        var_dump($e::class, $e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        concat!(
            // Zero divisor, MIN / -1 and an overflowing argument to intdiv.
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 fallback\n",
            // Only the final addition overflows. Both leaves succeed on replay.
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 native\n",
        ),
    );
}

#[test]
fn missing_non_integer_and_scalar_offsets_replay_warnings_before_argument_checks() {
    compare_checkout(
        r#"
set_error_handler(function ($level, $message, $file, $line) {
    var_dump($level, $message, $file, $line);
});
foreach ([['qty' => 1, 'pack' => 2], ['qty' => 1, 'unit_price' => '5', 'pack' => 2], 42] as $row) {
    try {
        checkout(0, [$row]);
        throw new Exception('expected strict argument check');
    } catch (TypeError $e) {
        var_dump($e->getMessage(), $e->getLine(), $e->getTraceAsString());
    }
}
"#,
        "phpc_native_1 fallback\nphpc_native_1 fallback\nphpc_native_1 fallback\n",
    );
}

#[test]
fn references_and_array_access_remain_observable_only_in_php() {
    compare_checkout(
        r#"
$row = ['qty' => 1, 'unit_price' => 5, 'pack' => 1];
$price = 8;
$items = [['qty' => 2, 'unit_price' => &$price, 'pack' => 1]];
var_dump(checkout(0, [&$row]), checkout(0, $items));
$probe = new class($row) extends ArrayObject {
    public function offsetGet(mixed $key): mixed {
        echo "read $key\n";
        $GLOBALS['price']++;
        return parent::offsetGet($key);
    }
};
array_unshift($items, $probe);
var_dump(checkout(0, $items), $price, $items[1]);
"#,
        concat!(
            "phpc_native_1 fallback\nphpc_native_0 native\n",
            "phpc_native_1 fallback\nphpc_native_0 native\n",
            "phpc_native_1 fallback\nphpc_native_0 native\nphpc_native_0 native\n",
        ),
    );
}

#[test]
fn branch_locals_must_be_defined_on_every_continuing_path() {
    // Only the independent later() should dispatch.
    for body in [
        "if ($n > 0) { $x = 1; } return $x;",
        "if ($n > 0) { $x = 1; } else { $x = $x + 1; } return $x;",
        "if ($n > 0) { $x = 1; } else { if ($n < 0) { $x = 2; } } return $x;",
        "if ($n > 0) { return 1; } return $missing + 2;",
        "if ($n == 0) { $x = 1; } else { $x = 2; } return $x;",
    ] {
        compare(
            &format!(
                r#"<?php
declare(strict_types=1);
function candidate(int $n): int {{ {body} }}
function later(int $n): int {{ return $n + 2; }}
set_error_handler(function ($level, $message, $file, $line) {{ var_dump($message, $line); }});
try {{ var_dump(candidate(0)); }} catch (TypeError $e) {{ echo $e->getMessage(); }}
var_dump(candidate(1), later(2));
"#
            ),
            "phpc_native_0 native\n",
        );
    }
}

#[test]
fn integer_foreach_preserves_iteration_order_and_shares_the_value_across_branches() {
    compare(
        r#"<?php
declare(strict_types=1);
function scale(int $value, int $factor): int { return $value * $factor; }
function fold(int $seed, array $numbers, int $factor): int {
    $total = $seed;
    foreach ($numbers as $number) {
        if (($number & 1) === 0) {
            $delta = intdiv($number, 2);
        } else {
            $delta = scale($number, $factor);
        }
        $total = $total * 10 + $delta;
    }
    return $total;
}
$packed = [4, 99, -3, 0];
unset($packed[1]);
$mixed = [9 => 6, 'remove' => 99, -4 => 5, 'end' => -2];
unset($mixed['remove']);
var_dump(fold(7, [], 2), fold(1, $packed, 3), fold(numbers: $mixed, factor: 2, seed: 0));
var_dump($packed, $mixed);
"#,
        &"phpc_native_1 native\n".repeat(3),
    );
}

#[test]
fn integer_foreach_replays_late_type_guards_references_and_overflow() {
    compare(
        r#"<?php
declare(strict_types=1);
function total(array $numbers): int {
    $sum = 17;
    foreach ($numbers as $number) { $sum += $number; }
    return $sum;
}
function guarded(array $numbers): int {
    $sum = 0;
    foreach ($numbers as $number) {
        if ($sum === 0) { $sum += $number; }
    }
    return $sum;
}
$numbers = array_fill(0, 2050, 1);
var_dump(total($numbers), total([PHP_INT_MIN, PHP_INT_MAX]));
foreach (['7', 7.0, true, null, [], new stdClass, PHP_INT_MAX] as $last) {
    $numbers['last'] = $last;
    try {
        var_dump(total($numbers));
    } catch (TypeError $e) {
        var_dump($e->getMessage(), $e->getFile(), $e->getLine(), $e->getTraceAsString());
    }
}
$value = 3;
$numbers['last'] =& $value;
var_dump(total($numbers), $value, guarded($numbers));
"#,
        &format!(
            "{}{}{}",
            "phpc_native_0 native\n".repeat(2),
            "phpc_native_0 fallback\n".repeat(8),
            "phpc_native_1 fallback\n",
        ),
    );
}

#[test]
fn integer_foreach_rejects_mixed_reads_writes_and_escaping_locals() {
    let bodies = [
        "foreach ($xs as $x) { if ($x > 0) { $sum += $x['n']; } } return $sum;",
        "foreach ($xs as $x) { if ($sum > 0) { $sum += $x->n; } else { $sum += $x; } } return $sum;",
        "foreach ($xs as $x) { $sum += $x; $x = 0; } return $sum;",
        "foreach ($xs as $x) { $xs[] = $x; } return $sum;",
        "foreach ($xs as &$x) { $sum += $x; } return $sum;",
        "foreach ($xs as $k => $x) { $sum += $x; } return $sum;",
        "foreach ($xs as $sum) { $sum += 1; } return $sum;",
        "foreach ($xs as $x) { $sum += $x; } return $x;",
        "foreach ($xs as $x) { $last = $x; } return $last;",
        "foreach ($xs as $x) { echo $x; $sum += $x; } return $sum;",
    ];
    let mut source = String::from("<?php declare(strict_types=1);\n");
    for (i, body) in bodies.iter().enumerate() {
        source.push_str(&format!(
            "function f{i}(array $xs): int {{ $sum = 0; {body} }}\n"
        ));
    }
    // A later independent function must be the first native dispatch.
    source.push_str(
        r#"function valid(array $xs): int {
    $sum = 0;
    foreach ($xs as $x) { $sum += $x; }
    return $sum;
}
var_dump(valid([1, 2, 3]));
"#,
    );
    compare(&source, "phpc_native_0 native\n");
}

#[test]
fn integer_foreach_under_ticks_stays_in_php() {
    compare(
        r#"<?php
declare(strict_types=1);
declare(ticks=1);
function total(array $numbers): int {
    $sum = 0;
    foreach ($numbers as $number) { $sum += $number; }
    return $sum;
}
$ticks = 0;
register_tick_function(function () use (&$ticks) { ++$ticks; });
var_dump(total([3, 4, 5]), $ticks);
"#,
        "",
    );
}

#[test]
fn foreach_requires_read_only_rows_and_cannot_define_locals_for_an_empty_input() {
    for body in [
        "foreach ($items as $item) { $last = $item['qty']; } return $last;",
        "foreach ($items as $item) { $total += $item['qty'] + $item; } return $total;",
        "foreach ($items as $item) { $total += $item['qty']; } return $item['qty'];",
        "foreach ($items as &$item) { $total += $item['qty']; } return $total;",
        "foreach ($items as $item) { $item['qty'] += 1; $total += $item['qty']; } return $total;",
        "foreach ($items as $item) { $total += $item['not-an-id']; } return $total;",
    ] {
        compare(
            &format!(
                r#"<?php
declare(strict_types=1);
function candidate(array $items): int {{ $total = 0; {body} }}
set_error_handler(function ($level, $message) {{ echo $message; }});
foreach ([[], [['qty' => 3, 'not-an-id' => 7]]] as $items) {{
    try {{ var_dump(candidate($items)); }} catch (TypeError $e) {{ echo $e->getMessage(); }}
}}
"#
            ),
            "",
        );
    }
}

#[test]
fn fully_qualified_division_honors_disabled_builtins_in_reusable_builds() {
    let dir = tempfile::tempdir().unwrap();
    let source = r#"<?php
declare(strict_types=1);
namespace Shop;
function splitCost(int $cents, int $parts): int {return \intdiv($cents, $parts);}
try { var_dump(splitCost(-13, 3)); } catch (\Error $e) { echo $e->getMessage(); }
"#;
    let entry = dir.path().join("entry.php");
    let build = dir.path().join("build");
    fs::write(&entry, source).unwrap();
    let result = phpc()
        .arg("build")
        .arg(&entry)
        .arg(&build)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    for (disabled, trace) in [("", "native"), ("intdiv", "fallback")] {
        let mut php = Command::new("php");
        php.args(["-n", "-d", &format!("disable_functions={disabled}")]);
        let stock = php.arg(&entry).output().unwrap();
        assert!(
            stock.status.success() && stock.stderr.is_empty(),
            "{stock:?}"
        );
        let result = Command::new("php")
            .args([
                "-n",
                "-d",
                &format!("disable_functions={disabled}"),
                "-d",
                &format!("extension={}", build.join("native.so").display()),
            ])
            .env("PHPC_TRACE", "1")
            .arg(build.join("main.php"))
            .output()
            .unwrap();
        assert_eq!(result.status, stock.status, "{result:?}");
        assert_eq!(result.stdout, stock.stdout);
        assert_eq!(result.stderr, format!("phpc_native_0 {trace}\n").as_bytes());
    }
}

#[test]
fn branch_joins_and_mask_precedence_survive_inlining() {
    compare(
        r#"<?php
declare(strict_types=1);
function charge(int $flags, int $price): int {
    if (($flags & 1) === 1) {
        $base = $price;
        $extra = 10;
    } else {
        $extra = $price;
        $base = 0;
    }
    return $base * 2 + $extra;
}
function quote(int $n, int $base): int {
    $bill = 0;
    for ($i = 1; $i <= $n; ++$i) {
        if ($i !== 2) { $bill += charge($i, $base); }
    }
    return $bill;
}
var_dump(quote(4, 17));
"#,
        "phpc_native_1 native\n",
    );
    // In PHP the strict comparison binds more tightly than bitwise &.
    compare(
        r#"<?php
declare(strict_types=1);
function masked(int $flags): int {
    $fee = 0;
    if ($flags & 2 === 2) { $fee = 7; }
    return $fee;
}
var_dump(masked(2));
"#,
        "",
    );
}

#[test]
fn checkout_cli_validates_native_json_and_replays_invalid_carts() {
    use std::io::Write;
    use std::process::Stdio;

    let dir = tempfile::tempdir().unwrap();
    let entry = dir.path().join("checkout.php");
    fs::write(&entry, include_bytes!("../examples/checkout/checkout.php")).unwrap();
    let build = dir.path().join("build");
    let result = phpc()
        .arg("build")
        .arg(&entry)
        .arg(&build)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");

    let invoke = |native: bool, input: &str| {
        let mut php = Command::new("php");
        php.arg("-n");
        if native {
            php.arg("-d")
                .arg(format!("extension={}", build.join("native.so").display()))
                .env("PHPC_TRACE", "1")
                .arg(build.join("main.php"));
        } else {
            php.arg(&entry);
        }
        let mut child = php
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        child
            .stdin
            .take()
            .unwrap()
            .write_all(input.as_bytes())
            .unwrap();
        child.wait_with_output().unwrap()
    };
    for (input, total) in [
        (include_str!("../examples/checkout/order.json"), Some(5359)),
        (
            r#"{"items":[{"unit_cents":5000,"quantity":1}]}"#,
            Some(5000),
        ),
        (
            r#"{"items":[{"unit_cents":4999,"quantity":1}]}"#,
            Some(5598),
        ),
        (r#"{"items":[{"unit_cents":10,"quantity":"2"}]}"#, None),
        (r#"{"items":[]}"#, None),
        ("{", None),
    ] {
        let stock = invoke(false, input);
        let actual = invoke(true, input);
        assert_eq!(actual.status, stock.status, "{input}");
        assert_eq!(actual.stdout, stock.stdout, "{input}");
        if let Some(cents) = total {
            assert!(actual.status.success());
            assert_eq!(
                actual.stdout,
                format!("{{\"total_cents\":{cents}}}\n").as_bytes()
            );
            assert_eq!(actual.stderr, b"phpc_native_3 native\n");
        } else {
            assert_eq!(actual.status.code(), Some(1));
            assert!(actual.stdout.is_empty());
            assert!(stock.stderr.starts_with(b"Invalid order: "));
            assert_eq!(
                actual
                    .stderr
                    .strip_prefix(b"phpc_native_3 fallback\nphpc_native_2 replay\n"),
                Some(stock.stderr.as_slice())
            );
        }
    }
}

#[test]
fn json_property_reads_guard_runtime_shape_and_replay_callbacks_once() {
    compare(
        r#"<?php
declare(strict_types=1);
function invoice(array $lines): int {
    $due = 0;
    foreach ($lines as $line) {
        if ($line->qty > 0) { $due += $line->price * $line->qty; }
    }
    return $due;
}
$lines = json_decode('[{"qty":0},{"price":120,"qty":2},{"qty":1,"price":300}]');
var_dump(invoice($lines), invoice([]));
$qty = 3;
$ref = (object) ['price'=>7];
$ref->qty =& $qty;
var_dump(invoice([$ref]), $qty);
$object = new class extends stdClass {
    public function __get($key) { echo "$key called\n"; return 3; }
};
var_dump(invoice([$lines[1], $object]));
set_error_handler(function ($severity, $message, $file, $line) { var_dump($message, $line); });
var_dump(invoice([(object) ['qty'=>1]]));
var_dump(invoice([(object) ['qty'=>1,'price'=>'17']]));
var_dump(invoice([['qty'=>1,'price'=>12]]));
$plain = $lines[1];
var_dump(invoice([&$plain]));
"#,
        &format!(
            "{}{}",
            "phpc_native_0 native\n".repeat(2),
            "phpc_native_0 fallback\n".repeat(6)
        ),
    );
}

#[test]
fn dynamic_mixed_and_writable_properties_stay_in_zend() {
    for statement in [
        "$sum += $line->$key;",
        "$sum += $line->qty + $line['qty'];",
        "$line->qty += 1; $sum += $line->qty;",
        "$sum += $line?->qty;",
    ] {
        compare(
            &format!(
                r#"<?php
declare(strict_types=1);
function invoice(array $rows): int {{
    $key = 1;
    $sum = 0;
    foreach ($rows as $line) {{ {statement} }}
    return $sum;
}}
$row = new ArrayObject(['qty' => 3]);
$row->qty = 2;
$row->{{1}} = 8;
var_dump(invoice([$row]), $row->qty);
"#
            ),
            "",
        );
    }
}

use std::fs;
use std::process::Command;

// These tests use one-operation wrappers to reach native entries. The default
// cost rule leaves such wrappers in Zend, so select every eligible function.
fn phpc() -> Command {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_phpc"));
    cmd.env("PHPC_COST_MODEL", "0");
    cmd
}

const RESPONSE: &str = r#"
function orderResponse(string $json): string {
    return json_encode(['total_cents' => priceOrder($json)], JSON_THROW_ON_ERROR) . "\n";
}
"#;
const ORDER: &str = r#"{"items":[{"unit_cents":5000,"quantity":1}]}"#;
const NATIVE: &str = "phpc_native_3 native\n";
const INVALID: &str = "phpc_native_3 fallback\nphpc_native_2 replay\n";

fn fixture(response: &str) -> String {
    // Keep only the three pricing functions, regardless of the example's CLI.
    let end = "return checkout($order->items, $discount);";
    let (prefix, _) = include_str!("../examples/checkout/checkout.php")
        .split_once(end)
        .unwrap();
    format!("{prefix}{end}\n}}\n{response}")
}

fn inspect(source: &str) -> Vec<serde_json::Value> {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("entry.php");
    fs::write(&script, source).unwrap();
    let output = phpc().arg("inspect").arg(script).output().unwrap();
    assert!(output.status.success(), "{output:?}");
    serde_json::from_slice(&output.stdout).unwrap()
}

fn build(source: &str) -> tempfile::TempDir {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("entry.php"), source).unwrap();
    let output = phpc()
        .current_dir(dir.path())
        .args(["build", "entry.php", "build"])
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    dir
}

fn compare(
    dir: &tempfile::TempDir,
    function: &str,
    disabled: &str,
    cases: &[(&str, &str)],
) -> String {
    let probe = r#"
require $argv[1];
json_decode('[[0]]', false, 1);
foreach (array_slice($argv, 3) as $input) {
    try {
        echo $argv[2]($input);
    } catch (Throwable $e) {
        var_dump($e::class, $e->getCode(), $e->getMessage(), $e->getLine());
    }
    if (json_last_error() !== JSON_ERROR_DEPTH) throw new Exception('JSON state changed');
}
"#;
    let run = |compiled| {
        let mut php = Command::new("php");
        php.current_dir(dir.path())
            .args(["-n", "-d", &format!("disable_functions={disabled}")]);
        let entry = if compiled {
            php.args(["-d", "extension=./build/native.so"])
                .env("PHPC_TRACE", "1");
            "build/main.php"
        } else {
            "entry.php"
        };
        php.args(["-r", probe, "--", entry, function])
            .args(cases.iter().map(|(input, _)| input))
            .output()
            .unwrap()
    };
    let stock = run(false);
    assert!(
        stock.status.success() && stock.stderr.is_empty(),
        "{stock:?}"
    );
    let actual = run(true);
    assert_eq!(actual.status, stock.status, "{actual:?}");
    let output = String::from_utf8(actual.stdout).unwrap();
    assert_eq!(
        output,
        String::from_utf8(stock.stdout).unwrap(),
        "{disabled}"
    );
    let trace: String = cases.iter().map(|(_, trace)| *trace).collect();
    assert_eq!(
        String::from_utf8(actual.stderr).unwrap(),
        trace,
        "{disabled}"
    );
    output
}

#[test]
fn response_uses_the_preceding_json_kernel_with_renamed_functions_and_key() {
    let response = RESPONSE
        .replace("orderResponse", "receipt")
        .replace("$json", "$payload")
        .replace("total_cents", "_amount2USD");
    let source = fixture(&response).replace("priceOrder", "quoteBasket");
    let kernels = inspect(&source);
    assert_eq!(kernels.len(), 4, "{kernels:?}");
    assert_eq!(kernels[2]["operation"], "checked_json");
    assert_eq!(kernels[3]["function"], "receipt");
    assert_eq!(kernels[3]["operation"], "checked_json_response");
    assert_eq!(kernels[3]["trace"], "phpc_native_3");
    assert_eq!(
        kernels[3]["response"],
        serde_json::json!({"decoder": 2, "key": "_amount2USD"})
    );
    let span = &kernels[3]["on_overflow"]["zend_bytes"];
    let start = span[0].as_u64().unwrap() as usize;
    let end = span[1].as_u64().unwrap() as usize;
    assert_eq!(
        &source[start..end],
        r#"return json_encode(['_amount2USD' => quoteBasket($payload)], JSON_THROW_ON_ERROR) . "\n";"#
    );
    assert_eq!(
        compare(&build(&source), "receipt", "", &[(ORDER, NATIVE)]),
        "{\"_amount2USD\":5000}\n"
    );
}

#[test]
fn misses_replay_validation_and_preserve_json_state_across_calls() {
    compare(
        &build(&fixture(RESPONSE)),
        "orderResponse",
        "",
        &[
            (ORDER, NATIVE),
            (r#"{"items":[],"discount_percent":99} trailing"#, INVALID),
            (r#"{"items":[],"discount_percent":99}"#, INVALID),
            (r#"{"items":[{"unit_cents":1,"quantity":0}]}"#, INVALID),
            (
                r#"{"items":[{"unit_cents":7,"quantity":3,"quantity":4}]}"#,
                NATIVE,
            ),
            (r#"{"\u0069tems":[{"unit_cents":7,"quantity":3}]}"#, NATIVE),
            (include_str!("../examples/checkout/order.json"), NATIVE),
        ],
    );
}

#[test]
fn disabled_builtins_preserve_php_call_order() {
    let dir = build(&fixture(RESPONSE));
    // Undefined json_encode fails before PHP evaluates its argument.
    compare(
        &dir,
        "orderResponse",
        "json_encode",
        &[(ORDER, "phpc_native_3 fallback\n")],
    );
    compare(&dir, "orderResponse", "count", &[(ORDER, INVALID)]);
    compare(
        &dir,
        "orderResponse",
        "intdiv",
        &[(
            ORDER,
            concat!(
                "phpc_native_3 fallback\nphpc_native_2 replay\n",
                "phpc_native_1 fallback\nphpc_native_0 fallback\n",
            ),
        )],
    );
}

#[test]
fn replacement_encoder_runs_in_php_with_the_native_price() {
    let source = fixture(RESPONSE)
        + r#"
function json_encode($value, $flags) {
    return 'custom=' . $value['total_cents'] . '/' . $flags;
}
"#;
    compare(
        &build(&source),
        "orderResponse",
        "json_encode",
        &[(ORDER, "phpc_native_3 fallback\nphpc_native_2 native\n")],
    );
}

#[test]
fn native_response_formats_the_full_signed_integer_range() {
    let source = fixture(RESPONSE).replace(
        "return $subtotal;",
        r#"
    if ($subtotal === 5000) { $subtotal = 0 - 9223372036854775807 - 1; }
    if ($subtotal === 5001) { $subtotal = 9223372036854775807; }
    if ($subtotal === 5002) { $subtotal = 0 - 17; }
    if ($subtotal === 5003) { $subtotal = 0; }
    if ($subtotal === 5004) { $subtotal += 9223372036854775807; }
    return $subtotal;"#,
    );
    let dir = build(&source);
    let output = compare(
        &dir,
        "orderResponse",
        "",
        &[
            (ORDER, NATIVE),
            (&ORDER.replace("5000", "5001"), NATIVE),
            (&ORDER.replace("5000", "5002"), NATIVE),
            (&ORDER.replace("5000", "5003"), NATIVE),
        ],
    );
    assert_eq!(
        output,
        concat!(
            "{\"total_cents\":-9223372036854775808}\n",
            "{\"total_cents\":9223372036854775807}\n",
            "{\"total_cents\":-17}\n",
            "{\"total_cents\":0}\n",
        )
    );
    // Overflow replays checkout, including its lineTotal call, before PHP
    // throws the original return-type error.
    compare(
        &dir,
        "orderResponse",
        "",
        &[(
            &ORDER.replace("5000", "5004"),
            concat!(
                "phpc_native_3 fallback\nphpc_native_2 replay\n",
                "phpc_native_1 fallback\nphpc_native_0 native\n",
            ),
        )],
    );
}

#[test]
fn near_matches_leave_the_response_in_php() {
    for (from, to) in [
        ("JSON_THROW_ON_ERROR", "0"),
        ("'total_cents'", "\"total_cents\""),
        ("'total_cents'", "'total-cents'"),
        ("'total_cents'", "'0'"),
        ("'total_cents'", "'2cents'"),
        ("'total_cents'", "'café'"),
        ("'total_cents'", "$json"),
        ("priceOrder($json)", "priceOrder(trim($json))"),
        ("priceOrder($json)", "priceOrder($other)"),
        ("priceOrder($json)", "lineTotal($json)"),
        ("priceOrder($json)", "later($json)"),
        ("=> priceOrder", "=> 1, 'other' => priceOrder"),
        (r#""\n""#, r#"'\n'"#),
        (r#" . "\n""#, ""),
        (
            "return json_encode",
            "echo 'side effect'; return json_encode",
        ),
    ] {
        let changed = RESPONSE.replace(from, to);
        assert_ne!(changed, RESPONSE);
        let kernels = inspect(&fixture(&changed));
        assert_eq!(kernels.len(), 3, "{changed}");
        assert_eq!(kernels[2]["operation"], "checked_json");
    }
}

#[test]
fn replay_is_scoped_to_the_verified_caller_and_preserves_php_frames() {
    let source = fixture(RESPONSE)
        + r#"
function secondResponse(string $s): string {
    return json_encode(['other' => priceOrder($s)], JSON_THROW_ON_ERROR) . "\n";
}
class Cart {
    public static function orderResponse(string $s): int { return priceOrder($s); }
}
function exercise(string $s): void {
    foreach (['orderResponse', 'secondResponse', 'priceOrder', 'Cart::orderResponse'] as $name) {
        try {
            var_dump($name($s));
        } catch (Throwable $e) {
            var_dump($e->getLine(), array_column($e->getTrace(), 'function'));
        }
    }
}
"#;
    let valid = concat!(
        "phpc_native_3 native\nphpc_native_4 native\n",
        "phpc_native_2 native\nphpc_native_2 native\n"
    );
    let invalid = concat!(
        "phpc_native_3 fallback\nphpc_native_2 replay\n",
        "phpc_native_4 fallback\nphpc_native_2 replay\n",
        "phpc_native_2 fallback\nphpc_native_2 fallback\n"
    );
    compare(
        &build(&source),
        "exercise",
        "",
        &[(ORDER, valid), ("{", invalid), (ORDER, valid)],
    );
}

#[test]
fn an_import_after_the_decoder_does_not_extend_json_recognition() {
    let source = fixture(&format!(
        "use function customEncoder as json_encode;\n{RESPONSE}"
    )) + "function later(int $x): int { return $x + 1; }";
    let kernels = inspect(&source);
    assert_eq!(kernels.len(), 4);
    assert_eq!(kernels[2]["operation"], "checked_json");
    assert_eq!(kernels[2]["schema"]["consumer"], 1);
    assert_eq!(kernels[3]["function"], "later");
}

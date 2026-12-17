use std::io::{Seek, Write};
use std::process::Command;

const CHECKOUT: &str = "examples/checkout/checkout.php";
const ORDER: &str = r#"{"items":[{"unit_cents":5000,"quantity":1}]}"#;
const NATIVE: &str = "phpc_native_2 native\n";
const INVALID: &str = "phpc_native_2 fallback\n";
const REPLAY: &str = "phpc_native_2 fallback\nphpc_native_1 native\n";

fn build() -> tempfile::TempDir {
    let dir = tempfile::tempdir().unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .args(["build", CHECKOUT])
        .arg(dir.path().join("build"))
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    dir
}

enum Mode {
    Document,
    Batch,
    Probe(&'static str),
}

fn compare(dir: &tempfile::TempDir, mode: Mode, input: &[u8], code: i32, traces: &[&str]) {
    let build = dir.path().join("build");
    let run = |compiled: bool| {
        // A batch can fill both output pipes before PHP finishes reading stdin.
        let mut stdin = tempfile::tempfile().unwrap();
        stdin.write_all(input).unwrap();
        stdin.rewind().unwrap();

        let mut php = Command::new("php");
        php.arg("-n").stdin(stdin);
        let entry = if compiled {
            php.arg("-d")
                .arg(format!("extension={}", build.join("native.so").display()))
                .env("PHPC_TRACE", "1");
            build.join("main.php")
        } else {
            CHECKOUT.into()
        };
        match mode {
            Mode::Document => php.arg(entry),
            Mode::Batch => php.arg(entry).arg("--batch"),
            Mode::Probe(script) => php.args(["-r", script, "--"]).arg(entry),
        };
        php.output().unwrap()
    };

    let stock = run(false);
    assert_eq!(stock.status.code(), Some(code), "{stock:?}");
    let actual = run(true);
    assert_eq!(actual.status, stock.status, "{actual:?}");
    let expected = String::from_utf8(stock.stdout).unwrap();
    let output = String::from_utf8(actual.stdout).unwrap();
    let mut lines = output.split_inclusive('\n');
    for (i, line) in expected.split_inclusive('\n').enumerate() {
        assert_eq!(lines.next(), Some(line), "stdout line {}", i + 1);
    }
    assert_eq!(lines.next(), None);
    let mut stderr = actual.stderr.as_slice();
    for (i, trace) in traces.iter().enumerate() {
        stderr = stderr.strip_prefix(trace.as_bytes()).unwrap_or_else(|| {
            panic!(
                "call {} expected {trace:?}, got {:?}",
                i + 1,
                String::from_utf8_lossy(&stderr[..stderr.len().min(64)])
            )
        });
    }
    assert_eq!(stderr, stock.stderr);
}

fn batch<S: AsRef<str>>(cases: &[(S, &str)]) {
    let mut input = String::new();
    let mut traces = Vec::new();
    for (record, trace) in cases {
        input.push_str(record.as_ref());
        input.push_str("\r\n");
        traces.push(*trace);
    }
    let code = i32::from(traces.contains(&INVALID));
    compare(&build(), Mode::Batch, input.as_bytes(), code, &traces);
}

#[test]
fn single_documents_preserve_cli_errors_and_consume_every_byte() {
    let dir = build();
    for (input, trace) in [
        (include_bytes!("../examples/checkout/order.json").as_slice(), NATIVE),
        (b" \n{\t\"discount_percent\" : 0,\r\n\"items\" : [ { \"quantity\" : 1 , \"unit_cents\" : 1 } ] }\t\n", NATIVE),
        (b"", INVALID),
        (b"{\"items\":[{}]}", INVALID),
        (b"{\"items\":[{\"unit_cents\":1,\"quantity\":1}],\"note\":\"\xff\"}", INVALID),
        (b"{\"items\":[{\"unit_cents\":1,\"quantity\":1}]}\0", INVALID),
        (b"{\"items\":[{\"unit_cents\":1,\0\"quantity\":1}]}", INVALID),
        (b"{\"items\":[{\"unit_cents\":1,\"quantity\":1}]}\n{}", INVALID),
        (b"\x0b{\"items\":[{\"unit_cents\":1,\"quantity\":1}]}", INVALID),
        (b"{\"items\":[{\"unit_cents\":1,\"quantity\":1}]}\x0c", INVALID),
    ] {
        compare(&dir, Mode::Document, input, i32::from(trace == INVALID), &[trace]);
    }
}

#[test]
fn field_order_whitespace_and_pricing_boundaries_stay_native() {
    let mut cases = Vec::new();
    for unit in [1, 4999, 5000, 9999, 1_000_000] {
        for qty in [1, 9, 10, 11, 1000] {
            for discount in [0, 17, 50] {
                let row = format!(r#"{{"unit_cents":{unit},"quantity":{qty}}}"#);
                let reversed = format!(r#"{{"quantity":{qty}, "unit_cents":{unit}}}"#);
                cases.push((
                    format!(r#"{{"items":[{row}],"discount_percent":{discount}}}"#),
                    NATIVE,
                ));
                cases.push((
                    format!(r#"{{"discount_percent":{discount}, "items":[{reversed},{row}]}}"#),
                    NATIVE,
                ));
            }
        }
    }
    let row = r#"{"unit_cents":1000000,"quantity":1000}"#;
    for (count, trace) in [(1000, NATIVE), (1001, INVALID)] {
        let rows = vec![row; count].join(",");
        cases.push((
            format!(r#"{{"items":[{rows}],"discount_percent":50}}"#),
            trace,
        ));
    }
    cases.push((ORDER.into(), NATIVE));
    batch(&cases);
}

#[test]
fn invalid_numbers_and_types_in_each_position_replay_without_coercion() {
    let mut cases = Vec::new();
    for value in [
        "null",
        "true",
        "false",
        r#""1""#,
        "[]",
        "{}",
        "-1",
        "1.0",
        "1e0",
        "1E+0",
        "01",
        "+1",
        "1.",
        "1e",
        "4294967297",
        "9223372036854775808",
        "18446744073709551617",
    ] {
        cases.push((
            format!(r#"{{"items":[{{"unit_cents":{value},"quantity":1}}]}}"#),
            INVALID,
        ));
        cases.push((
            format!(r#"{{"items":[{{"unit_cents":1,"quantity":{value}}}]}}"#),
            INVALID,
        ));
        cases.push((
            format!(r#"{{"items":[{{"unit_cents":1,"quantity":1}}],"discount_percent":{value}}}"#),
            INVALID,
        ));
    }
    batch(&cases);
}

#[test]
fn malformed_and_out_of_range_records_recover_on_the_next_order() {
    let mut cases = Vec::new();
    for record in [
        "",
        "null",
        "[]",
        "{}",
        r#"{"items":{}}"#,
        r#"{"items":[]}"#,
        r#"{"items":[null]}"#,
        r#"{"items":[{"unit_cents":1}]}"#,
        r#"{"items":[{"quantity":1}]}"#,
        r#"{"items":[{"unit_cents":0,"quantity":1}]}"#,
        r#"{"items":[{"unit_cents":1,"quantity":0}]}"#,
        r#"{"items":[{"unit_cents":1000001,"quantity":1}]}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1001}]}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1}],"discount_percent":51}"#,
        r#"{"items":[{"unit_cents":1 "quantity":1}]}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1}{"unit_cents":2,"quantity":1}]}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1},]}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1,}]}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1}],}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1}]}x"#,
        r#"{"items":[{"unit_cents":1,"quantity":1}],"extra":"\ud800"}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1}],"extra":[[[[[[[[[[[[[[[[0]]]]]]]]]]]]]]]]}"#,
    ] {
        cases.push((record, INVALID));
        cases.push((ORDER, NATIVE));
    }
    // Truncate at every token and inside literal keys.
    for end in 1..ORDER.len() {
        cases.push((&ORDER[..end], INVALID));
    }
    cases.push((ORDER, NATIVE));
    batch(&cases);
}

#[test]
fn php_resolves_extra_escaped_and_duplicate_keys_and_negative_zero() {
    batch(&[
        (
            r#"{"items":[{"unit_cents":7,"quantity":3}],"meta":{"items":[null]}}"#,
            REPLAY,
        ),
        (
            r#"{"items":[{"unit_cents":7,"sku":"x","quantity":3}]}"#,
            REPLAY,
        ),
        (r#"{"\u0069tems":[{"unit_cents":7,"quantity":3}]}"#, REPLAY),
        (r#"{"items":[{"unit_cents":7,"quantit\u0079":3}]}"#, REPLAY),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3}],"discount_percen\u0074":30}"#,
            REPLAY,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3}],"discount_percent":-0}"#,
            REPLAY,
        ),
        (
            r#"{"items":[],"items":[{"unit_cents":7,"quantity":3}]}"#,
            REPLAY,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3}],"items":[]}"#,
            INVALID,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3,"quantity":4}]}"#,
            REPLAY,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3,"unit_cents":0}]}"#,
            INVALID,
        ),
        (
            r#"{"discount_percent":50,"items":[{"unit_cents":7,"quantity":3}],"discount_percent":0}"#,
            REPLAY,
        ),
        (ORDER, NATIVE),
    ]);
}

#[test]
fn replay_preserves_exception_precedence_source_lines_and_json_error_state() {
    // Load the real CLI with one valid document, then call its functions in the same VM.
    let probe = r#"
$argc = 1;
json_decode('[[0]]', false, 1); // Seed JSON_ERROR_DEPTH, distinct from the syntax error below.
require $argv[1];
var_dump(json_last_error());
foreach ([
    '{"items":[],"discount_percent":99} garbage',
    '{"discount_percent":99,"items":[]}',
    '{"items":[{}],"discount_percent":99}',
    '{"items":[{"quantity":0,"unit_cents":0}]}',
    '{"items":[{"unit_cents":1,"quantity":2},{"unit_cents":2},{}]}',
    '{"items":[{"unit_cents":3,"quantity":2}],"extra":true}',
    '{"items":[{"unit_cents":3,"quantity":2}]}',
] as $input) {
    try {
        var_dump(priceOrder($input));
    } catch (JsonException | InvalidArgumentException $e) {
        var_dump($e::class, $e->getMessage(), $e->getLine());
    }
    var_dump(json_last_error());
}
"#;
    compare(
        &build(),
        Mode::Probe(probe),
        ORDER.as_bytes(),
        0,
        &[
            NATIVE, INVALID, INVALID, INVALID, INVALID, INVALID, REPLAY, NATIVE,
        ],
    );
}

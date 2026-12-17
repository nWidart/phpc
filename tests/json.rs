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
    // The batch reader allows a 1 MiB record plus CRLF. Bigger single
    // documents remain legal and should fall through to PHP intact.
    let mut padded = ORDER.as_bytes().to_vec();
    padded.resize(1_048_578, b' ');
    compare(&dir, Mode::Document, &padded, 0, &[NATIVE]);
    padded.push(b' ');
    compare(&dir, Mode::Document, &padded, 0, &[REPLAY]);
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
fn php_resolves_extra_escaped_and_duplicate_keys() {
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
            NATIVE,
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

// Different keys, variable names, bounds, defaults, row order and arithmetic.
// This also admits individual integers whose product can overflow.
const MEASURE: &str = r#"<?php
declare(strict_types=1);
function tally(array $samples, int $offset): int {
    $value = $offset;
    foreach ($samples as $sample) {
        $value += $sample->right * $sample->left;
    }
    return $value;
}
function measure(string $bytes): int {
    $root = json_decode($bytes, false, 16, JSON_THROW_ON_ERROR);
    if (!is_array($root->samples ?? null) || count($root->samples) < 1 || count($root->samples) > 3) {
        throw new InvalidArgumentException('rows');
    }
    $start = property_exists($root, 'start') ? $root->start : 7;
    if (!is_int($start) || $start < 2 || $start > 8) { throw new InvalidArgumentException('offset'); }
    foreach ($root->samples as $i => $point) {
        $x = $point->left ?? null;
        $y = $point->right ?? null;
        if (!is_int($x) || $x < 0 || $x > 9223372036854775807) { throw new InvalidArgumentException('left'); }
        if (!is_int($y) || $y < 0 || $y > 5) { throw new InvalidArgumentException('right'); }
    }
    return tally($root->samples, $start);
}
foreach ([
    '{"samples":[{"right":3,"left":11}]}',
    '{"start":2,"samples":[{"left":4,"right":1}]}',
    '{"samples":[{"left":1,"right":6}]}',
    '{"samples":[{"left":9223372036854775807,"right":2}]}',
] as $input) {
    try { var_dump(measure($input)); } catch (Throwable $e) { echo $e->getMessage(), $e->getLine(), "\n"; }
}
"#;

#[test]
fn derives_schema_and_reuses_consumer_checks_including_overflow() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("measure.php");
    std::fs::write(&script, MEASURE).unwrap();
    let build = dir.path().join("build");
    let result = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .arg("build")
        .arg(&script)
        .arg(&build)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    let inspect = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .arg("inspect")
        .arg(&script)
        .output()
        .unwrap();
    let kernels: serde_json::Value = serde_json::from_slice(&inspect.stdout).unwrap();
    assert_eq!(kernels[1]["operation"], "checked_json");
    let schema = &kernels[1]["schema"];
    assert_eq!(schema["list"], "samples");
    assert_eq!(schema["max_rows"], 3);
    assert_eq!(schema["default_option"], 7);
    assert_eq!(schema["consumer"], 0);
    for disabled in [
        "",
        "json_decode",
        "property_exists",
        "is_int",
        "count",
        "is_array",
    ] {
        let run = |native| {
            let mut cmd = Command::new("php");
            cmd.args(["-n", "-d", &format!("disable_functions={disabled}")]);
            if native {
                cmd.arg("-d")
                    .arg(format!("extension={}", build.join("native.so").display()))
                    .env("PHPC_TRACE", "1")
                    .arg(build.join("main.php"));
            } else {
                cmd.arg(&script);
            }
            cmd.output().unwrap()
        };
        let stock = run(false);
        let actual = run(true);
        assert!(
            stock.status.success() && stock.stderr.is_empty(),
            "{stock:?}"
        );
        assert_eq!(actual.status, stock.status);
        assert_eq!(actual.stdout, stock.stdout, "{disabled}");
        let expected = if disabled.is_empty() {
            "phpc_native_1 native\nphpc_native_1 native\nphpc_native_1 fallback\nphpc_native_1 fallback\nphpc_native_0 fallback\n".to_owned()
        } else {
            "phpc_native_1 fallback\n".repeat(4)
        };
        assert_eq!(actual.stderr, expected.as_bytes(), "{disabled}");
    }
}

#[test]
fn incomplete_proofs_leave_json_and_validation_in_php() {
    let dir = tempfile::tempdir().unwrap();
    let script = dir.path().join("change.php");
    for (from, to) in [
        ("16, JSON_THROW_ON_ERROR", "16, 0"),
        ("json_decode($bytes", "json_decode(trim($bytes)"),
        ("count($root->samples) > 3", "count($root->samples) > 1001"),
        (
            "property_exists($root, 'start')",
            "property_exists($root, 'other')",
        ),
        ("$x > 9223372036854775807", "$y > 9223372036854775807"),
        ("$y > 5", "$y >= 5"),
        ("$i => $point", "$start => $point"),
        ("$point->right", "$point->left"),
        ("$sample->right", "$sample->other"),
        (
            "$sample->right * $sample->left",
            "$sample['right'] * $sample['left']",
        ),
        ("return tally", "echo 'observable'; return tally"),
        ("$i => $point", "$_GET => $point"),
    ] {
        let changed = MEASURE.replace(from, to);
        assert_ne!(changed, MEASURE);
        std::fs::write(&script, changed).unwrap();
        let inspect = Command::new(env!("CARGO_BIN_EXE_phpc"))
            .arg("inspect")
            .arg(&script)
            .output()
            .unwrap();
        assert!(inspect.status.success(), "{to}: {inspect:?}");
        let kernels: Vec<serde_json::Value> = serde_json::from_slice(&inspect.stdout).unwrap();
        assert_eq!(kernels.len(), 1, "{to}");
        assert_eq!(kernels[0]["function"], "tally");
    }
}

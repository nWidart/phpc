use std::io::{Seek, Write};
use std::process::Command;

const CHECKOUT: &str = "examples/checkout/checkout.php";
const ORDER: &str = r#"{"items":[{"unit_cents":5000,"quantity":1}]}"#;
const NATIVE: &str = "phpc_native_3 native\n";
const INVALID: &str = "phpc_native_3 fallback\nphpc_native_2 replay\n";
const REPLAY: &str = "phpc_native_3 fallback\nphpc_native_2 replay\nphpc_native_1 native\n";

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

fn batch<S: AsRef<[u8]>>(cases: &[(S, &str)]) {
    let mut input = Vec::new();
    let mut traces = Vec::new();
    for (record, trace) in cases {
        input.extend_from_slice(record.as_ref());
        input.extend_from_slice(b"\r\n");
        traces.push(*trace);
    }
    let code = i32::from(traces.contains(&INVALID));
    compare(&build(), Mode::Batch, &input, code, &traces);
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
        r#"{"meta":{"items":[{"unit_cents":1,"quantity":1}]}}"#,
        r#"{"items":[{"unit_cents":1,"meta":{"quantity":1}}]}"#,
        r#"{"items":[{"quantity":1,"unit_cents_extra":1}]}"#,
        r#"{"items":[{"unit_cents":7,"quantity":3}],"m\u0065ta" 0}"#,
        r#"{"items":[{"unit_cents":7,"quantity":3,"s\"ku":}]}"#,
        // PHP objects reject a decoded leading NUL, even in an ignored subtree.
        r#"{"\u0000":0,"items":[{"unit_cents":7,"quantity":3}]}"#,
        r#"{"items":[{"unit_cents":7,"quantity":3,"\u0000sku":0}]}"#,
        r#"{"items":[{"unit_cents":7,"quantity":3,"meta":[{"\u0000x":1}]}]}"#,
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
fn extra_properties_in_any_position_stay_native() {
    batch(&[
        (
            r#"{"items":[{"unit_cents":7,"quantity":3}],"meta":{"items":[null]}}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":7,"sku":"x","quantity":3}]}"#,
            NATIVE,
        ),
        (
            r#"{"":true,"discount_percent":17,"注文":null,"items":[{"🏷":"café","quantity":10,"unit_cents":700,"sku":false},{"unit_cents":5,"quantity":2,"0":{}}],"items2":[]}"#,
            NATIVE,
        ),
        (
            r#"{"meta":1,"items":[{"sku":1,"unit_cents":100,"sku":2,"quantity":4}],"meta":{"x":1,"x":2},"discount_percent":25}"#,
            NATIVE,
        ),
        (
            r#"{"quantity":0,"items":[{"items":[],"quantity":1,"discount_percent":99,"unit_cents":7}],"unit_cents":-2}"#,
            NATIVE,
        ),
    ]);
}

fn with_metadata(value: &str) -> [String; 2] {
    [
        format!(r#"{{"meta" : {value} , "items":[{{"unit_cents":7,"quantity":3}}]}}"#),
        format!(r#"{{"items":[{{"unit_cents":7,"quantity":3,"meta":{value}}}]}}"#),
    ]
}

#[test]
fn ignored_values_accept_json_strings_numbers_literals_and_containers() {
    let mut cases = Vec::new();
    for value in [
        r#""""#,
        r#""],{\"quantity\":0} \\ \/ \b\f\n\r\t \u0000 \u20ac \uD83d\uDE80 é雪🚀""#,
        "0",
        "-0",
        "-123",
        "0.001",
        "-0.25e+2",
        "1E-9",
        "2e0",
        "18446744073709551617",
        "1e400",
        "true",
        "false",
        "null",
        "[]",
        "{}",
        r#"[ null, {"属性" : [true, false, {}, []], "items":0}, 3 ]"#,
    ] {
        for record in with_metadata(value) {
            cases.push((record, NATIVE));
        }
    }
    batch(&cases);
}

#[test]
fn metadata_depth_counts_the_enclosing_order_array_and_item() {
    // json_decode(..., 16) allows 15 open containers, including the root.
    let mut cases = Vec::new();
    for (open, close) in [("[", "]"), (r#"{"x":"#, "}")] {
        for depth in 12..=15 {
            let value = format!("{}0{}", open.repeat(depth), close.repeat(depth));
            let [root, item] = with_metadata(&value);
            cases.push((root, if depth <= 14 { NATIVE } else { INVALID }));
            cases.push((ORDER.into(), NATIVE));
            cases.push((item, if depth <= 12 { NATIVE } else { INVALID }));
            cases.push((ORDER.into(), NATIVE));
        }
    }
    batch(&cases);
}

#[test]
fn malformed_metadata_replays_and_recovers_on_the_next_order() {
    let mut cases = Vec::new();
    for value in [
        "",
        "nul",
        "truex",
        "False",
        "NaN",
        "+1",
        "-",
        "01",
        "-01",
        ".5",
        "1.",
        "1e",
        "1E-",
        r#""unterminated"#,
        r#""\x41""#,
        r#""\u123""#,
        r#""\u12g4""#,
        r#""\ud800""#,
        r#""\udc00""#,
        r#""\ud800\u0041""#,
        r#""\ud800\ud800""#,
        "\"raw\tcontrol\"",
        "\"raw\0nul\"",
        r#"{"\u0000key":0}"#,
        "[1,]",
        "[,1]",
        "[1 2]",
        "[1}",
        r#"{x:1}"#,
        r#"{"x" 1}"#,
        r#"{"x":}"#,
        r#"{"x":1,}"#,
        r#"{"x":1 "y":2}"#,
        r#"[{"x":[null,]}]"#,
    ] {
        for record in with_metadata(value) {
            cases.push((record, INVALID));
            cases.push((ORDER.into(), NATIVE));
        }
    }
    // Truncate after valid pricing fields, including inside escapes and delimiters.
    let order =
        r#"{"items":[{"unit_cents":7,"quantity":3}],"meta":[true,{"x":"\ud83d\ude80"},-2.5e+3]}"#;
    for end in order.find("meta").unwrap()..order.len() {
        cases.push((order[..end].into(), INVALID));
        cases.push((ORDER.into(), NATIVE));
    }
    batch(&cases);
}

#[test]
fn invalid_bytes_and_escapes_in_ignored_or_overwritten_values_replay_and_recover() {
    let mut cases = Vec::new();
    for bytes in [
        &b"\0"[..],
        b"\x80",
        b"\xc0\xaf",
        b"\xe0\x80\x80",
        b"\xed\xa0\x80",
        b"\xf0\x90\x80",
        b"\xf4\x90\x80\x80",
        b"\xff",
        br"\x41",
        br"\u123",
        br"\u12g4",
        br"\uD800",
        br"\uDC00",
        br"\uD800\u0041",
        br"\uD800\uD800",
    ] {
        for template in [
            r#"{"x@":0,"items":[{"unit_cents":7,"quantity":3}]}"#,
            r#"{"items":[{"unit_cents":7,"quantity":3}],"m\u0065ta@":0}"#,
            r#"{"items":[{"unit_cents":7,"quantity":3,"x@":0}]}"#,
            r#"{"items":[{"unit_cents":7,"quantity":3,"meta":[{"x@":1}]}]}"#,
            r#"{"items":[{"unit_cents":7,"quantity":3,"meta":["@"]}]}"#,
            r#"{"items":[{"unit_cents":"@","unit_cents":7,"quantity":3}]}"#,
            r#"{"items":[null,{"@":0}],"items":[{"unit_cents":7,"quantity":3}]}"#,
        ] {
            let (before, after) = template.split_once('@').unwrap();
            cases.push((
                [before.as_bytes(), bytes, after.as_bytes()].concat(),
                INVALID,
            ));
            cases.push((ORDER.as_bytes().to_vec(), NATIVE));
        }
    }
    batch(&cases);
}

#[test]
fn escaped_schema_and_ignored_names_stay_native() {
    batch(&[
        (
            r#"{"\u0069t\u0065\u006Ds":[{"quantit\u0079":3,"unit\u005fcents":7}],"discount_percen\u0074":30}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":7,"s\"ku":0,"quantity":3}],"m\u0065ta":0,"meta":1}"#,
            NATIVE,
        ),
        (
            r#"{"\uD83d\uDE80":0,"items":[{"unit_cents":7,"é\u20ac\/\b\f\n\r\t":0,"quantity":3}]}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3}],"meta":[{"x\\y":{"\u0069tems":null}}]}"#,
            NATIVE,
        ),
        // A decoded NUL inside a name must not truncate it to a schema key.
        (
            r#"{"items\u0000x":[],"items":[{"unit_cents":7,"quantity":3,"quantity\u0000":0}],"meta":{"\u0061\u0000":true}}"#,
            NATIVE,
        ),
    ]);
}

#[test]
fn last_decoded_schema_name_wins_natively() {
    batch(&[
        (
            r#"{"items":[{"unit_cents":7,"quantity":3}],"discount_percent":-0}"#,
            NATIVE,
        ),
        (
            r#"{"items":[],"items":[{"unit_cents":7,"quantity":3}]}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":1,"quantity":1}],"items":[{"unit_cents":7,"quantity":3}]}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3}],"items":[]}"#,
            INVALID,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3,"quantity":4}]}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3,"sku":"x","unit_cents":9}]}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3,"unit_cents":0}]}"#,
            INVALID,
        ),
        (
            r#"{"discount_percent":50,"items":[{"unit_cents":7,"quantity":3}],"discount_percent":0}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":1,"quantity":1}],"\u0069tems":[{"unit_cents":7,"quantity":3}]}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit\u005Fcents":7,"quantity":3,"unit_cents":9}]}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantit\u0079":3,"\u0071uantity":4}]}"#,
            NATIVE,
        ),
        (
            r#"{"discount_percent":50,"items":[{"unit_cents":7,"quantity":3}],"discount\u005fpercent":0}"#,
            NATIVE,
        ),
        (
            r#"{"items":[{"unit_cents":7,"quantity":3,"quantit\u0079":0}]}"#,
            INVALID,
        ),
        (ORDER, NATIVE),
    ]);
}

#[test]
fn only_the_last_scalar_must_be_an_in_range_integer() {
    let mut cases = Vec::new();
    for bad in [
        "null",
        "false",
        r#""3""#,
        "[]",
        r#"{"x":[1]}"#,
        "-1",
        "1000001",
        "1.0",
        "1e0",
        "-0.25E+2",
        "1e400",
        "9223372036854775808",
    ] {
        for (first, last, trace) in [(bad, "17", NATIVE), ("17", bad, INVALID)] {
            cases.push((
                format!(r#"{{"discount_percent":{first},"items":[{{"unit_cents":700,"quantity":3}}],"discount\u005fpercent":{last}}}"#),
                trace,
            ));
            cases.push((
                format!(r#"{{"items":[{{"unit\u005fcents":{first},"quantity":3,"unit_cents":{last}}}]}}"#),
                trace,
            ));
            cases.push((
                format!(r#"{{"items":[{{"quantity":{first},"unit_cents":700,"quantit\u0079":{last}}}]}}"#),
                trace,
            ));
        }
    }
    cases.push((
        r#"{"discount_percent":51,"items":[{"quantity":1001,"unit_cents":0,"quantity":1,"unit_cents":7,"quantity":null,"quantity":10}],"discount_percent":-0}"#.into(),
        NATIVE,
    ));
    batch(&cases);
}

#[test]
fn replacing_items_discards_all_previous_rows_and_validation_errors() {
    let row = r#"{"unit_cents":700,"quantity":3}"#;
    let good = format!("[{row}]");
    let full = vec![row; 1000].join(",");
    let oversized = format!("[{full},{row}]");
    let mut cases = Vec::new();
    for bad in [
        "null",
        "true",
        "1",
        r#""items""#,
        r#"{"0":{}}"#,
        "[]",
        "[null]",
        "[1]",
        "[[]]",
        "[{}]",
        r#"[{"quantity":1}]"#,
        r#"[{"unit_cents":1}]"#,
        r#"[{"unit_cents":1,"quantity":0},{"unit_cents":7,"quantity":3}]"#,
        r#"[{"unit_cents":7,"quantity":3},{"unit_cents":null,"quantity":1}]"#,
        &oversized,
    ] {
        cases.push((format!(r#"{{"items":{bad},"\u0069tems":{good}}}"#), NATIVE));
        cases.push((format!(r#"{{"items":{good},"\u0069tems":{bad}}}"#), INVALID));
    }
    cases.push((
        format!(r#"{{"items":[{full}],"discount_percent":25,"items":[null],"items":{good}}}"#),
        NATIVE,
    ));
    cases.push((format!(r#"{{"items":{good},"items":[{full}]}}"#), NATIVE));
    // Even beyond the row limit the whole discarded array must parse.
    cases.push((
        format!(r#"{{"items":[{full},{row},],"items":{good}}}"#),
        INVALID,
    ));
    cases.push((ORDER.into(), NATIVE));
    batch(&cases);
}

#[test]
fn overwritten_values_still_require_valid_json_at_their_original_depth() {
    let mut cases = Vec::new();
    for value in [
        "",
        "01",
        "-01",
        "1.",
        "1e+",
        "truex",
        "[1,]",
        r#"{"x":}"#,
        r#""\ud800""#,
        r#"{"\u0000key":0}"#,
    ] {
        cases.push((
            format!(r#"{{"discount_percent":{value},"discount_percent":3,"items":[{{"unit_cents":7,"quantity":3}}]}}"#),
            INVALID,
        ));
        cases.push((
            format!(r#"{{"items":[{{"quantity":{value},"quantity":3,"unit_cents":7}}]}}"#),
            INVALID,
        ));
        cases.push((
            format!(r#"{{"items":{value},"items":[{{"unit_cents":7,"quantity":3}}]}}"#),
            INVALID,
        ));
        cases.push((
            format!(r#"{{"items":[null,{{"unit_cents":{value}}}],"items":[{{"unit_cents":7,"quantity":3}}]}}"#),
            INVALID,
        ));
        cases.push((ORDER.into(), NATIVE));
    }
    for depth in [12, 13, 14, 15] {
        let value = format!("{}0{}", "[".repeat(depth), "]".repeat(depth));
        cases.push((
            format!(r#"{{"items":{value},"items":[{{"unit_cents":7,"quantity":3}}]}}"#),
            if depth <= 14 { NATIVE } else { INVALID },
        ));
        cases.push((
            format!(r#"{{"items":[{{"quantity":{value},"quantity":3,"unit_cents":7}}]}}"#),
            if depth <= 12 { NATIVE } else { INVALID },
        ));
    }
    batch(&cases);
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
    '{"items":[],"discount_percent":99,"meta":[true,]}',
    '{"items":[],"discount_percent":99,"meta":[{"\u0000x":0}]}',
    '{"items":[{"quantity":0,"unit_cents":0}],"x\uD800":1}',
    '{"items":[{"unit_cents":3,"quantity":2,"quantit\u0079":4}]}',
    '{"\u0069tems":[{"unit_cents":3,"quantity":2}]}',
    '{"items":[{"unit_cents":3,"quantity":2}],"extra":true}',
    '{"items":[{"unit_cents":3,"quantity":2}]}',
] as $input) {
    try {
        var_dump(priceOrder($input));
    } catch (JsonException | InvalidArgumentException $e) {
        var_dump($e::class, $e->getCode(), $e->getMessage(), $e->getLine());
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
            NATIVE,
            // The probe then calls priceOrder directly, bypassing orderResponse.
            &"phpc_native_2 fallback\n".repeat(8),
            &"phpc_native_2 native\n".repeat(4),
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
    '{"st\u0061rt":2,"s\u0061mples":[{"\u006ceft":4,"righ\u0074":1}]}',
    '{"samples":[{"right":2,"left":9223372036854775807}],"start":null,"samples":[{"left":11,"right":6,"righ\u0074":4}],"start":3}',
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
            "phpc_native_1 native\n".repeat(3)
                + "phpc_native_1 fallback\nphpc_native_1 fallback\nphpc_native_0 fallback\n"
        } else {
            "phpc_native_1 fallback\n".repeat(5)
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

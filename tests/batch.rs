use std::io::{Read, Write};
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::Duration;

const CHECKOUT: &str = "examples/checkout/checkout.php";
const ORDER: &str = r#"{"items":[{"unit_cents":5000,"quantity":1}]}"#;
const TOTAL: &str = "{\"total_cents\":5000}\n";

fn for_each_runtime(check: impl Fn(&mut Command, &str)) {
    let dir = tempfile::tempdir().unwrap();
    let build = dir.path().join("build");
    let result = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .args(["build", CHECKOUT])
        .arg(&build)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");

    let mut stock = Command::new("php");
    stock.args(["-n", "-f", CHECKOUT]);
    let mut compiled = Command::new("php");
    compiled
        .args(["-n", "-d"])
        .arg(format!("extension={}", build.join("native.so").display()))
        .env("PHPC_TRACE", "1")
        .arg("-f")
        .arg(build.join("main.php"));

    for (php, trace) in [(&mut stock, ""), (&mut compiled, "phpc_native_2 native\n")] {
        php.args(["--", "--batch"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        check(php, trace);
    }
}

fn compare(input: &str, expected: &str, code: i32, dispatches: &[&str]) {
    for_each_runtime(|php, trace| {
        let mut child = php.spawn().unwrap();
        child
            .stdin
            .take()
            .unwrap()
            .write_all(input.as_bytes())
            .unwrap();
        let out = child.wait_with_output().unwrap();
        assert_eq!(out.status.code(), Some(code), "{php:?} {out:?}");
        assert_eq!(String::from_utf8(out.stdout).unwrap(), expected, "{php:?}");
        assert_eq!(
            String::from_utf8(out.stderr).unwrap(),
            if trace.is_empty() {
                String::new()
            } else {
                dispatches
                    .iter()
                    .map(|event| format!("phpc_native_2 {event}\n"))
                    .collect()
            },
            "{php:?}"
        );
    });
}

#[test]
fn empty_stream_has_no_records() {
    compare("", "", 0, &[]);
}

#[test]
fn orders_reset_items_and_discount_and_accept_a_final_record_without_lf() {
    let sample = include_str!("../examples/checkout/order.json")
        .lines()
        .collect::<String>();
    compare(
        &format!("{sample}\r\n{ORDER}\n{sample}"),
        "{\"total_cents\":5359}\n{\"total_cents\":5000}\n{\"total_cents\":5359}\n",
        0,
        &["native"; 3],
    );
}

#[test]
fn invalid_records_report_physical_lines_and_never_reach_checkout() {
    let input = [
        ORDER,
        "",
        "{",
        "null",
        r#"{"items":[{"unit_cents":1,"quantity":1}],"discount_percent":false}"#,
        r#"{"items":[{"unit_cents":1,"quantity":1},{"unit_cents":2,"quantity":"3"}]}"#,
        ORDER,
    ]
    .join("\r\n");
    compare(
        &input,
        concat!(
            "{\"total_cents\":5000}\n",
            "{\"line\":2,\"error\":\"Syntax error\"}\n",
            "{\"line\":3,\"error\":\"Syntax error\"}\n",
            "{\"line\":4,\"error\":\"items must be an array of 1 to 1000 lines\"}\n",
            "{\"line\":5,\"error\":\"discount_percent must be an integer from 0 to 50\"}\n",
            "{\"line\":6,\"error\":\"items[1].quantity must be an integer from 1 to 1000\"}\n",
            "{\"total_cents\":5000}\n",
        ),
        1,
        &[
            "native", "fallback", "fallback", "fallback", "fallback", "fallback", "native",
        ],
    );
}

#[test]
fn byte_limit_excludes_terminators_and_oversized_records_are_drained_once() {
    let padding = " ".repeat(1_048_576 - ORDER.len());
    let exact = format!("{ORDER}{padding}");
    // All records are valid JSON. The fourth spans multiple reads and ends in a complete order.
    let input = format!(
        "{exact}\n{exact}\r\n{exact} \n{padding}{padding}{padding}{ORDER}\r\n{ORDER}\n{exact} "
    );
    compare(
        &input,
        concat!(
            "{\"total_cents\":5000}\n",
            "{\"total_cents\":5000}\n",
            "{\"line\":3,\"error\":\"record exceeds 1048576 bytes\"}\n",
            "{\"line\":4,\"error\":\"record exceeds 1048576 bytes\"}\n",
            "{\"total_cents\":5000}\n",
            "{\"line\":6,\"error\":\"record exceeds 1048576 bytes\"}\n",
        ),
        1,
        &["native"; 3],
    );
}

#[test]
fn metadata_and_crlf_can_cross_read_boundaries() {
    // Split a multibyte character, then CRLF, across 64 KiB boundaries.
    let prefix = r#"{"note":""#;
    let padding = "a".repeat(65535 - prefix.len());
    let first = format!("{prefix}{padding}🚀\",{}\n", &ORDER[1..]);
    let second_pad = " ".repeat(2 * 65536 - first.len() - ORDER.len() - 1);
    let stream = format!("{first}{ORDER}{second_pad}\r\n{ORDER}");
    compare(&stream, &TOTAL.repeat(3), 0, &["native"; 3]);
}

#[test]
fn first_response_is_available_while_stdin_is_still_open() {
    for_each_runtime(|php, trace| {
        let mut child = php.spawn().unwrap();
        writeln!(child.stdin.as_mut().unwrap(), "{ORDER}").unwrap();

        let mut stdout = child.stdout.take().unwrap();
        let (tx, rx) = mpsc::channel();
        thread::spawn(move || {
            let mut line = [0; TOTAL.len()];
            if stdout.read_exact(&mut line).is_ok() {
                let _ = tx.send((line, stdout));
            }
        });
        let Ok((line, stdout)) = rx.recv_timeout(Duration::from_secs(5)) else {
            let _ = child.kill();
            child.wait().unwrap();
            panic!("{php:?} did not respond before EOF");
        };
        child.stdout = Some(stdout);
        let out = child.wait_with_output().unwrap();
        assert_eq!(line, TOTAL.as_bytes(), "{php:?}");
        assert!(out.stdout.is_empty());
        assert!(out.status.success(), "{php:?} {out:?}");
        assert_eq!(out.stderr, trace.as_bytes());
    });
}

#[test]
fn packed_checkout_streams_without_source_and_preserves_partial_failure_status() {
    let dir = tempfile::tempdir().unwrap();
    let source = dir.path().join("checkout.php");
    std::fs::copy(CHECKOUT, &source).unwrap();
    let phpc = env!("CARGO_BIN_EXE_phpc");
    let packed = Command::new(phpc)
        .current_dir(dir.path())
        .args(["pack", "checkout.php", "bundle"])
        .output()
        .unwrap();
    assert!(packed.status.success(), "{packed:?}");
    std::fs::remove_file(source).unwrap();

    let mut child = Command::new(phpc)
        .current_dir(dir.path())
        .args(["exec", "bundle", "--batch"])
        .env("PHPC_TRACE", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    write!(child.stdin.take().unwrap(), "{ORDER}\n{{\n{ORDER}").unwrap();
    let result = child.wait_with_output().unwrap();
    assert_eq!(result.status.code(), Some(1), "{result:?}");
    assert_eq!(
        result.stdout,
        format!("{TOTAL}{{\"line\":2,\"error\":\"Syntax error\"}}\n{TOTAL}").as_bytes()
    );
    assert_eq!(
        result.stderr,
        b"phpc_native_2 native\nphpc_native_2 fallback\nphpc_native_2 native\n"
    );
}

use std::io::{self, Read, Seek, Write};
#[cfg(unix)]
use std::net::Shutdown;
#[cfg(unix)]
use std::os::fd::OwnedFd;
#[cfg(unix)]
use std::os::unix::net::UnixStream;
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::Duration;

const CHECKOUT: &str = "examples/checkout/checkout.php";
const ORDER: &str = r#"{"items":[{"unit_cents":5000,"quantity":1}]}"#;
const TOTAL: &str = "{\"total_cents\":5000}\n";

const NATIVE: &str = "phpc_native_3 native\n";
const INVALID: &str = "phpc_native_3 fallback\nphpc_native_2 fallback\n";
const BATCH: &[&str] = &["--batch"];
const BUFFERED: &[&str] = &["--batch", "--buffered"];

fn for_each_runtime(modes: &[&[&str]], check: impl Fn(Command, bool)) {
    let dir = tempfile::tempdir().unwrap();
    let build = dir.path().join("build");
    let result = Command::new(env!("CARGO_BIN_EXE_phpc"))
        .args(["build", CHECKOUT])
        .arg(&build)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");

    for args in modes {
        for compiled in [false, true] {
            let mut php = Command::new("php");
            php.arg("-n");
            if compiled {
                php.arg("-d")
                    .arg(format!("extension={}", build.join("native.so").display()))
                    .env("PHPC_TRACE", "1")
                    .arg("-f")
                    .arg(build.join("main.php"));
            } else {
                php.args(["-f", CHECKOUT]);
            }
            php.arg("--").args(*args);
            check(php, compiled);
        }
    }
}

// Staging finite input avoids filling an output pipe while still feeding stdin.
fn staged(input: &str) -> std::fs::File {
    let mut file = tempfile::tempfile().unwrap();
    file.write_all(input.as_bytes()).unwrap();
    file.rewind().unwrap();
    file
}

fn compare(input: &str, expected: &str, code: i32, dispatches: &[&str]) {
    for_each_runtime(&[BATCH, BUFFERED], |mut php, compiled| {
        let out = php.stdin(staged(input)).output().unwrap();
        assert_eq!(out.status.code(), Some(code), "{php:?} {out:?}");
        assert_eq!(String::from_utf8(out.stdout).unwrap(), expected, "{php:?}");
        let trace = if compiled {
            dispatches.concat()
        } else {
            String::new()
        };
        assert_eq!(String::from_utf8(out.stderr).unwrap(), trace, "{php:?}");
    });
}

#[test]
fn buffered_requires_batch_and_rejects_extra_arguments() {
    for_each_runtime(
        &[
            &["--buffered"],
            &["--buffered", "--batch"],
            &["--batch", "--unknown"],
            &["--batch", "--buffered", "--buffered"],
        ],
        |mut php, _| {
            let out = php.stdin(staged(ORDER)).output().unwrap();
            assert_eq!(out.status.code(), Some(2), "{php:?} {out:?}");
            assert!(out.stdout.is_empty(), "{php:?} {out:?}");
            assert_eq!(
                out.stderr, b"Usage: checkout [--batch [--buffered]]\n",
                "{php:?}"
            );
        },
    );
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
        &[NATIVE; 3],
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
        &[NATIVE, INVALID, INVALID, INVALID, INVALID, INVALID, NATIVE],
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
        &[NATIVE; 3],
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
    compare(&stream, &TOTAL.repeat(3), 0, &[NATIVE; 3]);
}

#[test]
fn first_response_is_available_while_stdin_is_still_open() {
    for_each_runtime(&[BATCH], |mut php, compiled| {
        let mut child = php
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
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
        assert_eq!(out.stderr, if compiled { NATIVE } else { "" }.as_bytes());
    });
}

#[cfg(unix)]
fn send_pending(client: &mut UnixStream, input: &str) {
    client.write_all(input.as_bytes()).unwrap();
    client
        .set_read_timeout(Some(Duration::from_millis(200)))
        .unwrap();
    let err = client.read(&mut [0]).expect_err("flushed below 64 KiB");
    assert!(matches!(
        err.kind(),
        io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut
    ));
    client
        .set_read_timeout(Some(Duration::from_secs(5)))
        .unwrap();
}

#[cfg(unix)]
#[test]
fn buffered_flushes_complete_blocks_before_eof_and_only_the_tail_at_eof() {
    const LIMIT: usize = 65_536;
    let order = format!("{ORDER}\n");
    // The error on line 3120 brings the first block to exactly 64 KiB.
    let first = TOTAL.repeat(3119) + "{\"line\":3120,\"error\":\"Syntax error\"}\n";
    assert_eq!(first.len(), LIMIT);
    // Use 15 five-digit totals to stop one byte short on the next block.
    let wide = order.replace("5000", "10000");
    let prefix = TOTAL.repeat(3105) + &TOTAL.replace("5000", "10000").repeat(15);
    assert_eq!(prefix.len(), LIMIT - 1);
    let second = prefix + TOTAL;

    for_each_runtime(&[BUFFERED], |mut php, compiled| {
        // A duplex socket bounds both reads and writes. Keep traces off the
        // pipes so they can't block PHP before it reaches the flush threshold.
        let (mut client, server) = UnixStream::pair().unwrap();
        let mut stderr = tempfile::tempfile().unwrap();
        let mut child = php
            .stdin(OwnedFd::from(server.try_clone().unwrap()))
            .stdout(OwnedFd::from(server))
            .stderr(stderr.try_clone().unwrap())
            .spawn()
            .unwrap();
        drop(php);
        client
            .set_write_timeout(Some(Duration::from_secs(5)))
            .unwrap();
        for (prefix, last, expected) in [
            (order.repeat(3119), "{\n", &first),
            (
                order.repeat(3105) + &wide.repeat(15),
                order.as_str(),
                &second,
            ),
        ] {
            send_pending(&mut client, &prefix);
            client.write_all(last.as_bytes()).unwrap();
            let mut block = vec![0; expected.len()];
            client.read_exact(&mut block).unwrap();
            assert!(block == expected.as_bytes(), "incorrect block before EOF");
        }
        send_pending(&mut client, &order);
        client.shutdown(Shutdown::Write).unwrap();
        let mut tail = String::new();
        client.read_to_string(&mut tail).unwrap();
        assert_eq!(child.wait().unwrap().code(), Some(1));
        assert_eq!(tail, TOTAL);
        stderr.rewind().unwrap();
        let mut trace = String::new();
        stderr.read_to_string(&mut trace).unwrap();
        let expected = if compiled {
            NATIVE.repeat(3119) + INVALID + &NATIVE.repeat(3122)
        } else {
            String::new()
        };
        assert!(trace == expected, "incorrect multi-block trace");
    });
}

#[test]
fn broken_output_reports_failure_on_immediate_block_and_tail_writes() {
    let block = format!("{ORDER}\n").repeat(65_536_usize.div_ceil(TOTAL.len()));
    for_each_runtime(&[&[], BATCH, BUFFERED], |mut php, _| {
        // A failed write must also override an invalid record's status 1.
        for input in [ORDER, "{\n", block.as_str()] {
            if !php.get_args().any(|a| a == "--batch") && input != ORDER {
                continue;
            }
            // Close the reader before spawn so even the first write must fail.
            let (reader, writer) = io::pipe().unwrap();
            drop(reader);
            let out = php
                .env_remove("PHPC_TRACE")
                .stdin(staged(input))
                .stdout(writer)
                .output()
                .unwrap();
            assert_eq!(out.status.code(), Some(2), "{php:?} {out:?}");
            assert_eq!(out.stderr, b"Cannot write checkout result\n", "{php:?}");
        }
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

    for args in [BATCH, BUFFERED] {
        let result = Command::new(phpc)
            .current_dir(dir.path())
            .args(["exec", "bundle"])
            .args(args)
            .env("PHPC_TRACE", "1")
            .stdin(staged(&format!("{ORDER}\n{{\n{ORDER}")))
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(1), "{result:?}");
        assert_eq!(
            result.stdout,
            format!("{TOTAL}{{\"line\":2,\"error\":\"Syntax error\"}}\n{TOTAL}").as_bytes()
        );
        assert_eq!(result.stderr, [NATIVE, INVALID, NATIVE].concat().as_bytes());
    }
}

#[test]
fn short_writes_resume_at_the_first_unwritten_byte_and_stop_on_zero() {
    // Limit stdout to three bytes at a time to exercise partial writes
    // deterministically. Keep stderr available for the zero-progress case.
    let probe = r#"
function fwrite($stream, $bytes) {
    if ($stream === STDERR) {
        return file_put_contents('php://stderr', $bytes);
    }
    static $calls = 0;
    ++$calls;
    if ($calls > 30) throw new Exception('no progress');
    if ($calls == 3 && getenv('STALL')) return 0;
    $written = substr($bytes, 0, 3);
    echo $written;
    return strlen($written);
}
$argc = 3;
$argv = ['checkout', '--batch', '--buffered'];
require 'examples/checkout/checkout.php';
"#;
    for stalled in [false, true] {
        let out = Command::new("php")
            .args(["-n", "-d", "disable_functions=fwrite", "-r", probe])
            .env("STALL", if stalled { "1" } else { "0" })
            .stdin(staged(&format!("{ORDER}\n{ORDER}\n")))
            .output()
            .unwrap();
        if stalled {
            assert_eq!(out.status.code(), Some(2), "{out:?}");
            assert_eq!(out.stdout, &TOTAL.as_bytes()[..6]);
            assert_eq!(out.stderr, b"Cannot write checkout result\n");
        } else {
            assert!(out.status.success(), "{out:?}");
            assert_eq!(out.stdout, TOTAL.repeat(2).as_bytes());
            assert!(out.stderr.is_empty());
        }
    }
}

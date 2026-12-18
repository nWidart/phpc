# Go and Rust quote workers

**Result:** This page has no measurements. It defines the fixed request, the exact 31-byte JSON response and the exit rules for the Go and Rust peers that the [worker pool benchmark](../pool.md) times.\
**Setup:** Pinned Go and Rust dependencies. Go uses an HTTP recorder. Rust calls the Axum router on a single-threaded Tokio runtime.\
**Status:** Current.

Build and check both peers from `benchmarks/laravel` with the pinned dependencies.

```sh
(cd go && go build -mod=readonly -o quote .)
cargo build --release --locked --manifest-path rust/Cargo.toml
python3 go/check_pool.py go/quote rust/target/release/quote
```

Run either binary with `--pool`. Each process boots once with testing settings,
memory sessions and cache, synchronous queues and telemetry disabled. It uses
the supplied `APP_KEY` or generates one per process if unset or empty. The
parent supplies stdin and stdout and controls concurrency across processes.

Send only this exact byte sequence, once per request. The escapes denote CR
and LF bytes.

```text
GET /quote HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n\r\n
```

Each worker dispatches complete requests sequentially, including pipelined
requests. It flushes each HTTP/1.1 200 OK response before reading the next
request. The response has one `Content-Length: 31`, JSON content type, a CRLF
blank line and exactly `{"currency":"EUR","total":3699}` with no final newline.
The adapter omits connection and transfer-encoding headers. Other headers
come from the framework, including separate `XSRF-TOKEN` and `laravel_session`
cookies and a request ID. Header order and casing can differ.

EOF between requests exits 0. A mismatched byte or EOF within a request exits
1 without a response for that request. Earlier responses remain complete.
Pool runs emit no timing or diagnostics on stderr. The check script tests both
exit paths, flushing on an open socket, pipelining, headers and the original
numeric benchmark invocation.

## Comparison limits

- Each request represents a fresh client. No cookies are replayed. The test
  does not verify returning sessions, token continuity or PHP cookie compatibility.
  In-memory stores can retain sessions for the lifetime of a run.
- Both workers validate a fixed frame and construct the original in-memory
  request. Go uses an HTTP recorder and Rust calls the Axum router on a
  single-threaded Tokio runtime. Neither runs a general HTTP server.
- Both run their own web middleware, currency middleware and pricing code.
  Pricing is called directly. Default middleware, container use, cookie
  serialization and termination differ from PHP Laravel.
- With a numeric argument, [compare.py](../compare.py) still gets one warm-up,
  the requested timed iterations, final JSON on stdout and nanoseconds on
  stderr. Go now uses a typed JSON response in both modes because its map
  could reverse the field order. Rebuild both peers for comparisons. Pool
  measurements include framing, body collection and transport for every
  response. The numeric Rust benchmark collects only the last body after timing.

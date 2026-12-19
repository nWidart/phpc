# HTTP supervisor for web executables

This Unix static library owns the TCP listener and a bounded pool of PHP
processes. Tokio runs Hyper HTTP/1.1 on a supervisor thread. Tower supplies connection metadata
to a single Axum handler. Web executables answer public asset hits in Rust.
All other accepted requests go to the same PHP entry point, which owns routing.
No PHP development server or external FastCGI service is involved.

[Build a web executable](https://nwidart.github.io/phpc/guides/web/#export-one-executable) to link the [site entry](src/site.rs)
and [blocking worker bridge](src/site/bridge.rs) to the embedded PHP adapter.
The Python [worker](tests/worker.py) tests the transport. A [C test worker](tests/site.c)
exercises the web executable's entry point, pool, probes and signals without PHP.

## Build and test

Run from the repository root with stable Rust, a C compiler and Python 3 on
Linux or macOS. This crate has its own manifest and lockfile.

```sh
cargo build --manifest-path server/Cargo.toml --release --locked
cargo fmt --manifest-path server/Cargo.toml --check
cargo test --manifest-path server/Cargo.toml --locked
python3 server/tests/transport.py
```

The Python suite builds the debug archive, links [a C consumer](tests/consumer.c)
against the public header and drives real loopback connections. It uses only
the Python standard library. The worker checks its inherited descriptors and
can simulate blocked I/O, malformed messages and process failures.

For a separate C host, include [phpc_server.h](include/phpc_server.h) and link
`server/target/release/libphpc_server_v1.a` after the calling objects. Obtain
the target's native linker flags with
`cargo rustc --manifest-path server/Cargo.toml --locked --release -- --print native-static-libs`.

## Start and stop

For a web executable, configure the [pool and deadlines](https://nwidart.github.io/phpc/guides/web/#run-the-executable)
at launch. All processes must send READY before the server announces its port.
The `healthcheck` command probes that listener and the entire pool over a Unix
socket identified by user, executable and bound address. Both ends check the
peer user. Linux uses an abstract address so a read-only container needs no
socket directory. macOS uses a private directory under `/tmp`. The two-second
probe deadline also covers connecting. SIGTERM or Ctrl-C closes admission and
lets active connections finish within the drain deadline. Workers use separate
process groups so a foreground interrupt reaches the supervisor first.

The public C v1 entry point keeps one worker, no extra queue and immediate
stop. It leaves signals to the host and creates no probe socket.
Zero-initialize `phpc_server_config_v1` and set `worker_path` to the executable
that implements worker mode. Use its absolute path for re-execution. Strings
need only remain valid during `phpc_server_start_v1`. A null address selects
`127.0.0.1`. An explicit numeric IPv4 or IPv6 address selects the interface.
Port zero lets the OS allocate a port.

The supervisor binds once and holds that same listening socket through worker
startup and replacement. It never probes a free port and rebinds. Only after
the worker sends READY does start return the actual port and a non-null
handle. On failure it returns -1, clears the handle and writes a diagnostic
to the optional error buffer. No worker starts if bind fails.
Call `phpc_server_stop_v1` once per live handle. It cancels connections, kills
and waits for the worker and joins the supervisor thread. The host must leave
reaping this child to the library.

## Public assets

The private site entry `phpc_site_main_v2` receives only the public tail of
the linked byte array. Each record contains a NUL-terminated UTF-8 URL path,
a NUL-terminated media type, a big-endian u64 length and the raw payload.
The [manifest parser](src/assets.rs) checks bounds and duplicate names before
binding. The PHP worker verifies the digest of both the private images and
the public range before sending READY. Rebuild the Rust archive with the
compiler. The standalone C supervisor API remains v1 and has no asset table.

After HTTP validation, exact `GET` and `HEAD` matches bypass worker admission.
Request body limits and connection deadlines still apply. Response bodies
borrow the immutable linked bytes. No request path is opened on disk.
See [asset selection and routing](https://nwidart.github.io/phpc/guides/web/#package-public-assets).

## Private stream v1

The supervisor creates an unnamed Unix stream socket pair and executes
`worker_path --phpc-worker` with `PHPC_WORKER_FD` set to the decimal number
of the blocking worker end. Only that end has close-on-exec cleared in the
child. The supervisor end, listener and accepted TCP streams stay close-on-exec.
The worker should set close-on-exec again and remove the variable immediately.
Standard input is null. Stdout and stderr remain separate diagnostic streams.
Treat the worker executable as trusted. This channel provides no sandbox.

All integers are unsigned, big-endian. Read and write **exactly** the requested
number of bytes across short transfers. A frame starts with 14 bytes in order.

| Field | Type | Meaning |
| --- | --- | --- |
| Version | u8 | 1 |
| Kind | u8 | See below |
| Request ID | u64 | 0 for READY, then 1, 2, … on this socket |
| Payload length | u32 | Bytes following the header |

Each exchange is half-duplex. The worker sends READY once after initialization.
Then repeat the following sequence for one ID at a time. Both peers must
check the version, kind, ID and size before allocating a payload.

| Kind | Sender | Payload | Occurrences |
| --- | --- | --- | --- |
| 0 READY | Worker | Empty | Once per process |
| 1 REQUEST | Supervisor | Request metadata, 1–65,536 bytes | One |
| 2 REQUEST_DATA | Supervisor | 1–16,384 binary bytes | Zero or more |
| 3 REQUEST_END | Supervisor | Empty | One |
| 4 RESPONSE | Worker | Response metadata, 1–65,536 bytes | One |
| 5 RESPONSE_DATA | Worker | 1–16,384 binary bytes | Zero or more |
| 6 RESPONSE_END | Worker | Empty | One |

A field is a u32 byte count followed by exactly those bytes, without a NUL
terminator. A header list is a u16 count followed by that many ordered
(name field, value field) pairs. The maximum is 100 pairs. Reject truncated
fields, extra bytes and unexpected frames.

**REQUEST** carries these items in order.

1. Method, raw origin-form target including any query, `HTTP/1.1` and scheme (`http` or `https`),
   each as a field. The target starts with `/`. Percent escapes must be complete
   hex pairs. Reject `%00` in the path, fragments, backslashes and absolute URLs. Preserve
   escaped separators, repeated keys and a trailing question mark.
2. Local IP field and u16 port, then peer IP field and u16 port. IPs are numeric
   text from the accepted socket by default.
3. Header list in received order, preserving name case and repeated fields.
   Outer header whitespace is stripped. Values and body chunks are bytes.

The C v1 host passes the original fields and endpoints. Web executables
[consume forwarding fields](https://nwidart.github.io/phpc/guides/web-operations/#establish-the-public-origin)
before encoding REQUEST. For a configured proxy, the effective Host, scheme,
server port and client IP describe the public request and the peer port is zero.

Require one Host with a nonempty ASCII host name or bracketed IPv6 literal
and an optional decimal u16 port. In the SAPI bridge, derive
`server_name` from Host without its port or IPv6 brackets, using the local
IP when a host name is unavailable. Keep the effective Host for `HTTP_HOST`
and use the encoded server port for `SERVER_PORT`. Split the query on the first literal
`?` before any decoding.

The HTTP head is capped at 32 KiB. Only a single decimal Content-Length or a
single chunked Transfer-Encoding is allowed. Conflicting or repeated framing,
trailers, upgrades and CONNECT are unsupported. Hyper removes chunk framing.
Use REQUEST_END for the body boundary even when the original headers describe
chunking. Consume the entire request before writing RESPONSE. A worker needing
a length in advance for uploads can spool the bounded body while reading it.

**RESPONSE** contains a u16 final HTTP status (200–599) and a header list.
The supervisor validates header syntax and forbids Connection, Keep-Alive,
Proxy-Connection, Transfer-Encoding, TE, Trailer and Upgrade. On HTTP output
Hyper may group fields by name. Repeated values keep their order and each
Set-Cookie stays separate.

For ordinary responses, an optional single decimal Content-Length must match
the total data bytes. The supervisor uses HTTP chunked framing so it can
withhold the final chunk until RESPONSE_END. For HEAD it consumes and bounds
the chunks but sends no body. A supplied length describes the corresponding
GET representation. Statuses 204, 205 and 304 permit no data frames. Omit
Content-Length on 204 and use only zero if supplied on 205.

RESPONSE_END means the response is complete and the exchange can be released.
It carries **no PHP exit status**. A handled PHP `exit(42)` can still complete a
valid HTTP response. The adapter owns PHP shutdown and cleanup. An EOF, crash
or zero process exit without RESPONSE_END never completes an exchange.

## Capacity and failure behavior

| Setting | Default when zero | Scope |
| --- | --- | --- |
| `timeout_ms` | 30,000 | Initial worker readiness, then a deadline per accepted connection |
| `request_bytes` | 8 MiB | Total decoded request bytes |
| `response_bytes` | 64 MiB | Total worker response data bytes, including suppressed HEAD data |

The listener handles one request per connection. It accepts up to 64 connections
or the admission limit plus one, whichever is larger. After HTTP validation
the pool caps outstanding requests at workers plus queue slots. Waiters
acquire the next idle channel in FIFO order. A full admission queue, a queue
timeout or shutdown returns 503 before dispatch. A cancelled waiter releases
its reservation. The supervisor awaits socket writes during upload and polls
response frames as Hyper can send them, applying backpressure in either direction.

The connection deadline covers reading the HTTP head and body, waiting for
a worker, worker I/O and sending the response. A blocked connection gets
at most 100 ms extra to flush the result. Oversized requests get 413, worker failures before
response headers get 502 and an expired dispatch gets 504 when still writable.
An incomplete head may simply time out. After streaming begins, failure closes
the connection without a successful chunk terminator.

If an exchange is interrupted before a valid RESPONSE_END, the supervisor
discards the socket and kills and reaps the worker. The supervisor checks
idle workers every 250 ms and again before dispatch. EOF or unsolicited data
retires the process. Each empty slot has one restart task. It waits 250 ms
before launching a replacement, doubling the delay after failed starts up
to five seconds. Each attempt has the configured readiness deadline. Other
workers keep serving requests. **Never retry the affected request**, even if
no response bytes reached the client. The application may have committed effects.

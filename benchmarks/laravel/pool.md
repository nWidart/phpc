# Persistent Laravel workers with bounded concurrency

**Result:** Eight workers with two requests in flight and no extra queue gave the best returning-client throughput: 31,337 and 29,080 requests/s in the two sweeps, with p95 below 1 ms. At eight workers on fresh quotes, standalone was 40% faster than stock PHP (32,650 vs 23,269 requests/s), while Go and Rust reached 62,060 and 51,778. More workers gave inconsistent throughput and much longer stalls.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0, 4,818 vendor VM modules.\
**Status:** Current.

A [later re-run](../rerun-2026-12-18.md) repeated the headline measurements on this page at `b94f892`.

The [Unix pool](../../src/pool/mod.rs) keeps a fixed number of child processes alive. Each has one private loopback TCP connection inherited on stdin and stdout. An ephemeral listener connects the two ends and closes before launch. The [driver](../../examples/pool/main.rs) uses one independent client thread per worker. This measures a local application worker behind a client, excluding a public HTTP server, TLS, a proxy, network distance and a database.

See [worker startup, replacement and authentication](lifecycle.md) for concurrent cache extraction, the fresh-client recycling experiment and a separate authenticated workload.

For open-loop authentication traffic, [session-aware admission](admission.md) covers automatic worker selection, overload, lost responses and process replacement.

## Results on macOS arm64

PHP 8.4.29 NTS, Laravel 13.46.0 and 16 logical CPUs. The package contained 77 Composer packages, 4,818 vendor VM modules and two native application methods. Both preflights observed 381 VM loads. All 2,217,600 timed requests across the two sweeps passed. One-minute host load rose from 16.14 to 22.59 in the ascending sweep and moved from 20.64 to 18.45 in the descending sweep, reaching 28.0. All workers and clients shared the host.

**Eight workers with two in flight per connection and no extra queue** gave the highest returning-client throughput with p95 below 1 ms in both sweeps. Additional workers gave inconsistent throughput and much longer stalls. On the descending sweep, standalone throughput at eight workers was 40% higher than stock PHP on fresh quotes and 42% higher with returning clients. These are whole-build comparisons with stock measured once per configuration. Most of the gain over a single worker comes from parallel execution. Per-worker costs still matter.

Requests/s with two in flight per connection. Pairs show ascending / descending sweeps. Stock ran only in the second sweep. Only the first four throughput columns use the same fresh-client request.

| Workers | Stock PHP | Standalone | Go | Rust | Standalone returning | Returning p95 µs |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 3,375 | 4,707 / 4,623 | 24,201 / 23,318 | 24,549 / 24,168 | 4,257 / 4,176 | 580 / 634 |
| 2 | 6,625 | 9,165 / 9,175 | 41,490 / 41,302 | 43,344 / 40,936 | 8,436 / 8,261 | 592 / 640 |
| 4 | 13,025 | 18,145 / 17,599 | 61,105 / 47,830 | 50,974 / 50,105 | 16,190 / 16,212 | 625 / 653 |
| 8 | 23,269 | 30,832 / 32,650 | 61,863 / 62,060 | 53,188 / 51,778 | 31,337 / 29,080 | 669 / 734 |
| 12 | 24,455 | 36,795 / 30,814 | 61,814 / 54,325 | 51,435 / 46,595 | 30,864 / 30,664 | 1350 / 1340 |
| 16 | 27,838 | 34,337 / 29,154 | 60,338 / 57,716 | 50,708 / 54,040 | 31,254 / 29,164 | 2005 / 2326 |

Returning-client scheduling at eight workers, with individual request and queue times in µs. Each row represents 38,400 requests. The extra queue increased latency with no throughput gain in either sweep.

| Sweep | Window + queue | Requests/s | Queue p95 | p50 | p95 | p99 | Max | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Ascending | 1 + 0 | 19,552 | 12 | 382 | 490 | 759 | 8,443 | 19 |
| Ascending | 2 + 0 | 31,337 | 21 | 458 | 669 | 842 | 1,516 | 0 |
| Ascending | 2 + 2 | 31,283 | 685 | 921 | 1,295 | 1,589 | 2,409 | 37 |
| Descending | 1 + 0 | 19,002 | 15 | 391 | 522 | 710 | 8,501 | 8 |
| Descending | 2 + 0 | 29,080 | 24 | 492 | 734 | 1,042 | 8,343 | 52 |
| Descending | 2 + 2 | 26,239 | 1015 | 1,012 | 1,845 | 2,858 | 10,767 | 1,414 |

At 16 workers the two returning sweeps had 3,858 and 4,856 requests over 2 ms, with maxima of 77.6 and 121.6 ms. Individual latency on fresh quotes also varied. At eight workers standalone p95 was 755 / 619 µs, Go 314 / 322 µs and Rust 365 / 366 µs. Both peers plateaued well before 16 workers. The shared load generator and host can limit these rates. These figures do not establish the maximum throughput of any framework.

A separate eight-worker run with 16 rounds of 4,000 returning requests per worker passed all 512,000 requests at **29,190 requests/s**. Median latency was 477 µs, p95 782 µs, p99 1,224 µs, maximum 21.55 ms and 1,016 requests exceeded 2 ms. Queue p95 was 26 µs. Launch plus warmup took 9.14 s with all eight workers starting on an empty cache. With the preflight already complete the eight-worker returning pools in the two sweeps took 0.59 / 0.62 s to launch and warm. The preflight itself costs time and is reported separately by the runner. The cold observation is a single sample.

## Reproduce

Use the [framework prerequisites](../../examples/frameworks/README.md), macOS standalone tools and Python 3.9+. Run from the repository root. Omit the peer builds, peer checks and both peer flags for PHP-only measurements.

```sh
cargo build --release --locked --bin phpc --example pool
cargo test --locked --test pool
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
cp benchmarks/laravel/pool.php "$app/"
target/release/phpc standalone --composer-vm \
  --laravel-http=actions,session,cookies,history,transients,routes,wire \
  "$app/pool.php" "$out/standalone"
mv "$app" "$out/original"

(cd benchmarks/laravel/go && go build -mod=readonly -o "$out/go" .)
cargo build --release --locked --manifest-path benchmarks/laravel/rust/Cargo.toml
rust="$PWD/benchmarks/laravel/rust/target/release/quote"
python3 benchmarks/laravel/go/check_pool.py "$out/go" "$rust"
python3 benchmarks/laravel/pool.py "$out/standalone" \
  --go "$out/go" --rust "$rust" > "$out/ascending.json"
python3 benchmarks/laravel/pool.py "$out/standalone" \
  --stock "$out/original/pool.php" --go "$out/go" --rust "$rust" \
  --workers 16 12 8 4 2 1 > "$out/descending.json"
```

The [runner](pool.py) generates an ephemeral application key and private temporary directory. Each worker gets its own state directory and an empty PATH. The optional stock control uses the local PHP CLI with `-n` and the moved source tree. The standalone preflight checks two quotes, VM loading of the Laravel router, both native application methods and three wire helpers per quote. Timed runs disable tracing, share the primed extraction directory and include independent worker startup plus 40 warmups per worker in a separate field. The launcher can use private module storage when another process holds the module cache lock.

## Admission and failure handling

- Select a stable worker index for each client. The pool supports 1–32 workers, 1–8 unanswered requests per connection and 0–64 additional outstanding requests per worker. The driver caps the sum at four so each returning client has at most one outstanding request.
- `try_submit` reserves a slot before writing. A full worker returns `WouldBlock` without submission. No automatic overflow to another process occurs. The maximum accepted, incomplete work is workers × (window + queue). Each worker handles requests sequentially. An independent writer can fill the window while the reader waits.
- Give the pool one complete, trusted frame per call. The [reader](../../src/pool/protocol.rs) expects one ordered HTTP/1.1 response with a single explicit length. Limits are 16 KiB per request, 16 KiB and 64 fields for response headers, and 64 KiB for the body. It rejects transfer encoding and connection upgrades. A response deadline starts at the beginning of the write. Time waiting for a slot on the socket is separate.
- Dropping a ticket discards the result while preserving stream order. On malformed output, timeout or child failure, outstanding tickets on the failed stream can lose their results. The pool never retries a request whose side effects are unknown. `finish` drains healthy workers, checks EOF and exit status, and reports errors. Dropping the pool aborts workers and their private process groups. No automatic replacement or session migration is provided.

## Workloads and timing

Fresh clients send identical GET /quote bytes and receive the same 31-byte JSON body and two cookies. PHP runs the web stack including termination, then destroys the fresh array session. The [Go and Rust adapters](go/pool.md) validate the fixed request and construct framework requests in memory. They use their own web stacks, direct pricing calls and different cookie formats. Their stores may retain sessions. Go uses GOMAXPROCS=1 and Rust uses a single-threaded Tokio runtime per process. Matching the transport and limits leaves differences in middleware and application work.

The [Laravel worker](pool.php) also exercises four returning clients per process. Each 20-request cycle includes seven quotes, four late static matches, seven valid bindings, an invalid enum and a missing route. The driver checks status, body, content type, cookies and visit counts. The worker checks exact jar replay, distinct session IDs and CSRF tokens, and continuity across requests. It saves and clears the session, flushes queued cookies and resets scoped instances and facades. A missing route leaves the previous jar intact. These checks cover this fixture only. Arbitrary application globals, singletons, authentication and persistent connections still need isolation tests.

Each configuration runs eight rounds of 600 requests per worker in one pool. Runtime order rotates with worker count. Each round starts all producers together and ends with the slowest validated response. Throughput divides total requests by summed round wall time, including preparation and client checks. Individual latency runs from admission through complete response parsing, including time queued before writing and waiting behind earlier requests. Queue time ends when the writer starts the frame. The JSON reports nearest-rank percentiles, maxima, counts over 2 ms and per-round samples. A failed check, worker stderr or bad exit invalidates the run. This closed-loop schedule bounds demand. It cannot predict tails under an independent arrival rate.

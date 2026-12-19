# Laravel HTTP with uncompressed hot modules

**Result:** Leaving 466 traced VM modules uncompressed raised one-worker Laravel JSON throughput from 48.31 to 112.77 requests/s with GCC HYBRID and from 47.16 to 107.98 with GCC CALL. The HYBRID executable grew from 53.57 MB to 64.65 MB. For this route, avoiding repeated decompression mattered much more than changing the Zend dispatcher.

**Setup:** 19 December 2026, 08:56 CET. Apple M3 Max, 16 logical CPUs, macOS 27.2.1 arm64, one-minute load 20.8–25.3 at round boundaries. PHP 8.4.29 NTS, Laravel 13.46.0, GCC 16.2.0, Rust 1.99.0. Local web SDK packages from `96f3d63`, [driver](dispatch.py) at `a21a93f`.

**Status:** Current. All 1,920 timed requests passed. The training and measured route are identical. Treat this as a diagnostic for a known hot path. The default SDK and application storage policy remain unchanged.

## Results

Median round throughput and pooled request latency in milliseconds. Each row has eight rounds of 60 requests. Percentiles use nearest rank.

| GCC dispatch | Storage | Executable bytes | Requests/s | p50 | p95 | p99 | Worst |
|---|---|---:|---:|---:|---:|---:|---:|
| CALL | Default | 53,555,704 | 47.16 | 41.863 | 44.962 | 46.633 | 47.769 |
| CALL | Trace-selected | 64,635,256 | 107.98 | 18.283 | 19.554 | 20.545 | 21.587 |
| HYBRID | Default | 53,571,992 | 48.31 | 41.065 | 43.322 | 44.407 | 47.107 |
| HYBRID | Trace-selected | 64,651,544 | 112.77 | 17.692 | 18.951 | 20.394 | 20.730 |

Storage selection won every paired round for both dispatchers. Median within-round throughput gains were 129.3% for CALL and 133.9% for HYBRID. At fixed storage, changing from CALL to HYBRID gained 2.4% with default compression and 3.8% with selection, winning seven of eight pairs each. Ratios of the displayed medians differ from the median paired ratios. The smaller gains deserve a repeat on an idle host.

The [embedded loader](../../experiments/embedded/load.inc) expands compressed images on each load. Uncompressed images skip that allocation and inflate step. Both paths still copy the image into Zend's request arena, verify it and relocate pointers. The comparison includes changes in binary layout and memory access. It does not time zlib in isolation. The server still starts and shuts down PHP requests, and Laravel still boots for each request.

The extra 11,079,552 bytes bought lower median and tail latency here. Before choosing a default, test a fixed size budget against other routes and applications, including cold process launches and memory use with multiple workers. This trial measures none of those.

## Method and checks

This separate run uses the two GCC archives from the [packaged HTTP comparison](dispatch.md). It rebuilds both default applications alongside the candidates. The PHP builds use `-O2 -g0`, no JIT and the full web extension profile. Both use the same Rust listener and system C compiler for the generated helpers. Both candidates pass the same `--raw-modules=TRACE` to `phpc build --web`, leaving other modules on the default storage policy.

The driver takes two traces from GCC CALL using separate training state. It starts with an empty state directory and restarts the server with the resulting Laravel manifests. It combines the module names from both traces. An initial attempt shared training state with one preflight. The mismatched traces stopped the run before timing. With training isolated, all four moved binaries produced matching traces at each stage. The first request loaded 466 modules and the repeat loaded 447. Both invoked the same two native helpers.

As in the [main comparison](dispatch.md#validation), the driver verifies the SDK payloads, VM dispatch and signatures, checks the response against stock PHP and removes staging inputs. Each executable receives private external state. Tracing is disabled for timing. The [client](dispatch_client.rs) sends fresh, cookie-free loopback HTTP/1.1 connections to the Laravel quote route with JSON requested. There is one worker, queue capacity 64 and two closed-loop client threads per server. There is no TLS, proxy or external database.

Each server receives an untimed response check and ten warmups per client. Four balanced orders run twice. Each build appears in every position twice and follows each other build twice. Only one server receives traffic at a time. Each client sends 30 requests per round. Wall time runs from the first thread leaving the barrier through the last read. Per-request latency spans connect through EOF, including queueing. Startup and training are excluded. Bad status, framing, body, server diagnostics and missing samples fail the run.

## Reproduce

Follow the [SDK and fixture preparation](dispatch.md#reproduce) from the repository root. Retain the three export directories and the locked Laravel fixture. Run the storage diagnostic separately from other load or build jobs.

~~~sh
python3 -B benchmarks/web/dispatch.py target/sdk target/apps/laravel \
  --storage --rounds 8 --requests 30 --raw target/storage-requests.jsonl > target/storage.json
~~~

The [round data](module-storage-samples.json) includes the archive and trace hashes, execution order, load, wall times and latency summaries. The optional JSON Lines file records each request in nanoseconds.

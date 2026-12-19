# Laravel HTTP under a binary size cap

**Result:** With 4 MiB above the compressed executable, JSON-trained selection raised median Laravel throughput from 47.30 to 66.14 requests/s for JSON and from 44.34 to 60.60 for Blade. The same byte limit without training delivered 47.70 and 45.00 requests/s. Collect a representative trace when size matters. Leaving every traced module uncompressed was faster still, at 108.48 and 93.71 requests/s, but exceeded the cap by 6,868,736 bytes.

**Setup:** 19 December 2026, 09:17–09:18 CET. Compiler and driver at `bda3c41`, local GCC 16.2.0 HYBRID runtime from the `96f3d63` export, PHP 8.4.29 NTS, Laravel 13.46.0 and Rust 1.99.0. Apple M3 Max, 16 logical CPUs, macOS 27.2.1 arm64. One-minute host load ranged from 14.1 to 23.6 at round boundaries.

**Status:** Current. All 5,120 timed requests across the initial run and [SDK repeat](#repeat-after-sdk-integration) passed. This is a warm, single-worker benchmark on the build Mac. Both response formats share one route. The Blade view was absent from training. Cold launches, peak memory, other applications and Linux throughput remain unmeasured.

## Space and throughput

Each row uses the same application and server. The cap was 57,803,144 bytes, exactly 4 MiB above the default build. Both capped binaries finished 256 bytes under it.

| Storage | Selected VM modules | File bytes | JSON requests/s | Blade requests/s |
|---|---:|---:|---:|---:|
| Default compression | — | 53,608,840 | 47.30 | 44.34 |
| Automatic, no trace | 1,386 of 6,223 | 57,802,888 | 47.70 | 45.00 |
| JSON trace, capped | 348 of 466 | 57,802,888 | 66.14 | 60.60 |
| JSON trace, uncapped | All 466 | 64,671,880 | 108.48 | 93.71 |

The table shows medians of eight rounds. Relative to default compression, the median **paired** throughput gain with a capped trace was 40.0% on JSON and 36.2% on Blade. It beat the untrained selection in all 16 comparisons. Uncapped selection gained 132.6% and 108.4% over default. Paired gains use the ratios within each round and can differ from ratios of the displayed medians.

The untrained selection won six of eight JSON rounds and five of eight Blade rounds against default. Its paired gains of 1.8% and 1.5% are small enough to be noise on this busy host. It also had slightly worse Blade p95 latency. Counting selected modules alone is a poor guide to performance. A trace limits the candidate set to modules the application actually loaded. Of 466 observed modules, 447 loaded four times and 19 loaded once. This trial changes both eligibility and weighting, so it cannot isolate the value of frequency weighting alone.

## Latency

Pooled latency in milliseconds across 320 requests per cell, nearest-rank percentiles. The two clients share a single worker.

| Response | Storage | p50 | p95 | p99 | Worst |
|---|---|---:|---:|---:|---:|
| JSON | Default | 41.856 | 45.836 | 47.862 | 52.857 |
| JSON | Automatic | 41.511 | 44.808 | 45.449 | 46.810 |
| JSON | Capped trace | 29.930 | 32.713 | 33.743 | 36.305 |
| JSON | Uncapped trace | 18.040 | 20.227 | 21.183 | 21.580 |
| Blade | Default | 44.869 | 47.169 | 52.910 | 58.915 |
| Blade | Automatic | 44.422 | 47.677 | 50.645 | 57.823 |
| Blade | Capped trace | 32.616 | 35.100 | 36.256 | 36.975 |
| Blade | Uncapped trace | 21.269 | 22.929 | 23.763 | 28.621 |

## Repeat after SDK integration

A separate run at `20e20cc` on 19 December 2026, 09:22–09:23 CET, used the same host, PHP export, client and workload after integrating the new SDK launcher. The packaged compiler located its runtime without an environment override. I verified HYBRID dispatch in all four linked web executables. The two runs had identical training and preflight trace hashes. All 2,560 additional timed requests passed. One-minute load ranged from 12.7 to 15.6. The following results stand alone. The paired change compares each build with the default in this repeat.

The default executable used 53,608,888 bytes. Both capped builds used 57,802,936 of 57,803,192 bytes. The automatic build selected 1,383 modules and the trained build selected 348. The unrestricted build used 64,671,928 bytes. The automatic selection count varied slightly between builds. The cap applies to each final file independently.

| Response | Storage | Median requests/s | Paired change | p50 ms | p95 ms | p99 ms | Worst ms |
|---|---|---:|---:|---:|---:|---:|---:|
| JSON | Default | 44.22 | — | 44.997 | 46.726 | 48.134 | 50.686 |
| JSON | Automatic | 44.98 | +1.8% | 44.266 | 45.941 | 48.173 | 49.126 |
| JSON | Capped trace | 61.38 | +39.3% | 32.558 | 33.682 | 34.712 | 37.223 |
| JSON | Uncapped trace | 100.84 | +126.1% | 19.636 | 21.244 | 23.819 | 25.065 |
| Blade | Default | 43.13 | — | 46.326 | 48.825 | 50.936 | 55.848 |
| Blade | Automatic | 44.01 | +1.4% | 45.363 | 47.113 | 55.833 | 97.767 |
| Blade | Capped trace | 59.10 | +36.8% | 33.870 | 35.172 | 37.689 | 48.451 |
| Blade | Uncapped trace | 92.53 | +115.6% | 21.583 | 24.301 | 31.695 | 33.806 |

The capped trace beat automatic selection in every paired round again. The untrained build had a 97.767 ms Blade stall. Its p95 improved relative to default, but p99 and the maximum worsened. These samples do not isolate the cause.

## What the comparison measures

All four builds use the same local macOS web SDK v0.1.0, PHP 8.4.29 NTS with GCC HYBRID dispatch, the full web extension profile and no JIT. The SDK repackages the PHP export from the [dispatch experiment](dispatch.md) with the compiler and Rust server from the tested revision in each run. I verified the archive checksum, matched the installed runtime library, producer and extension registry to that export, and checked HYBRID dispatch in the SDK CLI and a linked CLI executable. The [driver](budget.py) verifies the signature and system library dependencies of each moved web executable.

The fixture uses the locked [Laravel application](../../examples/frameworks/README.md) with its stock bootstrap and the [same staging changes](dispatch.py) as the earlier HTTP runs. All four builds use `phpc build --web --trust-laravel`. The two capped builds receive the same absolute `--binary-budget` in bytes. The trained and unrestricted builds share a `--raw-modules=TRACE` input. The [selection rule](https://nwidart.github.io/phpc/guides/module-storage/#limit-the-final-executable-size) estimates bytes spared from decompression per extra byte in the file. It has no direct measurement of CPU time.

Training uses four JSON responses from the default binary. The first request starts with empty state. Three restarts reuse its Laravel manifests. The driver preserves duplicate loads, isolates training state, checks the reported counts and sizes against the actual files, and requires the unrestricted file to exceed the cap. It compares both responses with stock PHP, deletes staging inputs and verifies the moved binaries twice with private state. Preflights check status, exact body, content type, two cookies, native calls and matching VM traces across all four builds. The compiled Blade view loads only for HTML.

The [Rust client](dispatch_client.rs) opens fresh, cookie-free loopback HTTP/1.1 connections. Each server runs one worker with queue capacity 64. Two closed-loop client threads request `GET /quote` with either JSON or HTML in the Accept header. Each build receives a response check and ten warmups per client before each workload. Four balanced orders run twice. Each build occupies each position twice and follows each other build twice. Only one server receives traffic at a time.

Each round times 20 requests per client per build, from the first thread leaving the barrier through the last read. Individual latency spans connect through EOF, including queueing. The client checks status, framing and exact response bytes. Unexpected server diagnostics, failed requests and missing samples stop the run. Timings exclude compilation, training, server startup, tracing and warmup. There is no TLS, reverse proxy, external database or production traffic.

## Reproduce

Follow the [GCC HYBRID preparation](dispatch.md#reproduce) for `target/sdk/hybrid` and install the locked fixture under `target/apps`. Only the HYBRID export is required. The commands below use the current SDK name and pass the SDK directory explicitly. For the repeat, the driver omitted the `PHPC_EMBED_RUNTIME` override in `link()` to exercise SDK discovery. At the measured revision, replace `phpc-sdk-` with `phpc-web-sdk-`. Package the current checkout into a new output directory and use a fresh filename for the optional request log.

~~~sh
set -eu
python3 -B experiments/embedded/package.py target/sdk/hybrid target/dist
(cd target/dist && shasum -a 256 -c *.sha256)
mkdir target/consumer
tar xf target/dist/phpc-sdk-*.tar.gz -C target/consumer
mv target/consumer/phpc-sdk-* target/consumer/moved
python3 -B benchmarks/web/budget.py target/consumer/moved target/apps/laravel \
  --rounds 8 --requests 20 --raw target/budget-requests.jsonl > target/budget.json
~~~

The [initial run](module-budget-samples.json) and [repeat](module-budget-repeat.json) record hashes, training counts, preflight proofs, load, order, individual batch wall times and latency summaries. The optional JSON Lines file contains per-request nanoseconds.

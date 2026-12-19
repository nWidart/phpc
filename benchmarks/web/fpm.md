# PHP-FPM and phpc behind Nginx

**Result:** With four returning clients, stock PHP-FPM served 9,478 mixed requests/s and phpc served 7,683, a 19% regression. The executable improved p95 from 0.832 to 0.630 ms but raised p99 from 2.245 to 3.219 ms. On the 20,000-line quote alone, throughput rose from 2,689 to 7,944 requests/s. FPM was the better fit for this cart workload. Measure how often the application actually uses native code before sizing a deployment.

**Setup:** 19 December 2026, 09:08–09:10 CET. Apple M3 Max, 16 logical CPUs, 128 GiB, macOS 27.2.1. Docker Desktop Engine 29.10.1, Linux arm64 VM with four CPUs. Two workers, one CPU per backend, PHP 8.4.29 NTS, Nginx 1.27.5, SQLite and file sessions. Driver `8c08865`, SDK `c64f772`. Two blocks with reversed order.

**Status:** Current. All 770,944 timed requests passed. This is a bounded loopback comparison on a busy shared machine. It excludes TLS, a remote database, framework boot and external clients. The [earlier loopback study](README.md) used different servers and timing boundaries.

## Why the rankings changed

The sustained mix included one quote per eight requests. Its median fell from 0.558 ms on FPM to 0.342 ms on phpc. The other seven requests all had higher medians on phpc. Across the three cart reads per cycle, pooled median latency rose from 0.242 to 0.341 ms. For the full mix phpc spent 130.0 µs of backend CPU per request against 105.0 µs on FPM. Nginx spent 35.3 and 34.5 µs respectively. This places most of the extra CPU cost behind the proxy. The experiment cannot split it between Rust admission, worker communication and PHP startup or bytecode loading.

Both sustained blocks favored FPM. In block one FPM served 9,655 requests/s and phpc 7,413. In block two phpc served 7,954 and FPM 9,300. The short cart tests with one or two clients changed winners across blocks. Those differences are inconclusive. The eight-client FPM cart test varied from 10,385 to 14,852 requests/s and the load generator was throttled in both windows. Treat short-window maxima as observations, not capacity estimates.

The faster p95 hid stalls. Across the two sustained windows, 753 FPM requests (0.26%) and 1,231 phpc requests (0.53%) exceeded 10 ms. Every route had such delays. The worst sustained stall came on an FPM write and a phpc cart read. Both backends consumed nearly one CPU and both were throttled. Neither Nginx nor the client recorded throttling during sustained load. In the quote-only sweep, FPM p99 rose from 0.797 ms at one client to 48.968 ms at eight. Its backend recorded no throttling at one client and 950 ms of cumulative throttling at eight. The readings are consistent with CPU limits affecting tails. They cannot assign individual stalls to scheduling or SQLite locks.

## Warm HTTP results

Each pair pools two windows. Latencies are milliseconds. CPU is backend CPU time per attempted request. The sustained rows use the same mixed cycle for two 15-second windows per server.

| Workload | Clients | Server | Requests | Requests/s | p50 | p95 | p99 | Worst | CPU µs |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| Cart | 1 | FPM | 3,200 | 4,074 | 0.225 | 0.351 | 0.452 | 2.093 | 97.6 |
| Cart | 1 | phpc | 3,200 | 3,853 | 0.243 | 0.333 | 0.458 | 2.021 | 153.8 |
| Cart | 2 | FPM | 3,200 | 8,104 | 0.216 | 0.324 | 0.456 | 10.637 | 93.2 |
| Cart | 2 | phpc | 3,200 | 7,995 | 0.226 | 0.292 | 0.384 | 12.708 | 134.3 |
| Cart | 4 | FPM | 3,200 | 12,485 | 0.249 | 0.401 | 0.535 | 31.061 | 72.3 |
| Cart | 4 | phpc | 3,200 | 8,497 | 0.346 | 0.534 | 0.713 | 32.361 | 133.0 |
| Cart | 8 | FPM | 3,200 | 12,223 | 0.414 | 0.759 | 1.006 | 51.970 | 71.1 |
| Cart | 8 | phpc | 3,200 | 7,519 | 0.734 | 1.063 | 1.771 | 40.546 | 142.6 |
| Mixed | 1 | FPM | 25,600 | 3,867 | 0.215 | 0.526 | 0.598 | 6.268 | 121.7 |
| Mixed | 1 | phpc | 25,600 | 3,491 | 0.277 | 0.394 | 0.509 | 11.935 | 160.5 |
| Mixed | 2 | FPM | 25,600 | 7,651 | 0.203 | 0.534 | 0.660 | 9.478 | 120.7 |
| Mixed | 2 | phpc | 25,600 | 6,303 | 0.260 | 0.438 | 1.553 | 21.030 | 155.4 |
| Mixed | 4 | FPM | 25,600 | 9,628 | 0.246 | 0.816 | 2.387 | 42.445 | 102.9 |
| Mixed | 4 | phpc | 25,600 | 7,684 | 0.337 | 0.606 | 2.135 | 36.524 | 129.8 |
| Mixed | 8 | FPM | 25,600 | 9,999 | 0.556 | 1.896 | 4.236 | 23.114 | 100.7 |
| Mixed | 8 | phpc | 25,600 | 7,959 | 0.674 | 1.837 | 10.379 | 40.879 | 126.5 |
| Quote | 1 | FPM | 3,200 | 1,841 | 0.520 | 0.638 | 0.797 | 11.129 | 390.6 |
| Quote | 1 | phpc | 3,200 | 3,281 | 0.274 | 0.478 | 0.823 | 2.010 | 174.2 |
| Quote | 2 | FPM | 3,200 | 2,650 | 0.518 | 0.726 | 1.727 | 38.958 | 397.7 |
| Quote | 2 | phpc | 3,200 | 6,206 | 0.240 | 0.542 | 1.167 | 11.011 | 161.0 |
| Quote | 4 | FPM | 3,200 | 2,689 | 0.786 | 1.162 | 43.477 | 52.385 | 385.1 |
| Quote | 4 | phpc | 3,200 | 7,944 | 0.340 | 0.581 | 0.896 | 37.395 | 134.8 |
| Quote | 8 | FPM | 3,200 | 2,800 | 1.583 | 2.446 | 48.968 | 53.297 | 382.7 |
| Quote | 8 | phpc | 3,200 | 7,604 | 0.663 | 0.948 | 1.419 | 48.724 | 126.5 |
| Sustained | 4 | FPM | 284,400 | 9,478 | 0.255 | 0.832 | 2.245 | 36.212 | 105.0 |
| Sustained | 4 | phpc | 230,544 | 7,683 | 0.335 | 0.630 | 3.219 | 42.220 | 130.0 |

The mix produced 89,968 each of the expected 403, 422 and 404 responses. The other 501,040 responses were HTTP 200. There were zero unexpected statuses, wrong bodies, cookie changes, transport failures, capacity rejections, timeouts, final cart mismatches or backend OOM kills.

## Sustained resources and first request

CPU is a percentage of one logical CPU. Throttling is the cgroup's cumulative throttled time across the two windows. Memory is in MiB. The median uses 60 samples per component and server. These short runs cannot establish long-term memory stability.

| Stack | Component | CPU | Throttled seconds | Median MiB | Peak MiB |
|---|---|---:|---:|---:|---:|
| FPM | Backend | 99.5% | 5.25 | 13.34 | 18.60 |
| phpc | Backend | 99.9% | 8.26 | 19.82 | 25.21 |
| FPM | Nginx | 32.7% | 0 | 2.73 | 9.41 |
| phpc | Nginx | 27.1% | 0 | 3.17 | 9.83 |
| FPM | Client | 66.3% | 0 | 44.24 | 60.13 |
| phpc | Client | 58.1% | 0 | 42.19 | 59.98 |

The first cold login took 7.179 and 7.317 ms on FPM, 6.621 and 6.606 ms on phpc. Two observations each are insufficient to rank cold starts. Host load started at 50.15 / 39.84 / 34.44 and ended at 33.32 / 36.20 / 33.67. The one-minute average ranged from 30.61 to 50.15. The separate SDK dispatch study had finished before this run. Other desktop processes remained active.

## What ran

The [driver](fpm/compare.py) at `8c08865` used the [Linux arm64 SDK](https://github.com/nWidart/phpc/actions/runs/50461055049) built at `c64f772` for #107. Its compiler and Rust server sources match `ef8fd51`. The archive SHA-256 was `b8db72ed10ccf28152281a390552a500d5a03d7db10ad6243db8f21117ed41f2`. The [Dockerfile](fpm/Dockerfile) built stock FPM from unmodified php-src `7d70f887545452179c543abf44c97d643498f62d` with the SDK's [configure script](../../experiments/embedded/configure.sh), `-O2 -g0`, curl, PDO MySQL and `--enable-fpm`. Both ran the same [plain PHP app](fpm/index.php) and [quote code](app/index.php), without a framework. No JIT, profiler or timed tracing.

- Each backend had two persistent workers, a five-second timeout and no recycling. Both ran as UID 10001 in the same Debian 12 image with one CPU, 192 MiB including swap, 32 processes, a read-only root and a fresh 32 MiB tmpfs for SQLite 3.40.1 and PHP file sessions. PHP had a 128 MiB memory limit. The [FPM pool](fpm/pool.conf) used static scheduling and a listen backlog of 16. The Rust listener used 16 queue slots. Kernel backlog and application admission have different semantics. The sweep stayed below both limits.
- A single-worker [Nginx 1.27.5 configuration](fpm/nginx.conf) switched only the upstream directive between FastCGI and HTTP/1.1. Both upstream connections closed after each response. Nginx and the Python 3.13.18 clients each had separate cgroups with the same limits as the backend. All three shared one loopback namespace with no external network or published ports. The limits and Nginx pin come from the [deployment checks](../../tests/web_release/operations.py).
- Before timing, two users received distinct HttpOnly session cookies, returned on new connections, rejected a write to another cart and read back distinct totals. An HTTP profile check matched PHP version, NTS, application extensions, memory limit, session handler, SQLite and OPcache. FPM registered `cgi-fcgi` and cached the script in shared OPcache. The executable registered `phpc` and used embedded file-cache-only images. Those differences and upstream protocols are part of the serving stacks.
- With `PHPC_TRACE=1` on a separate executable instance, login and cart operations emitted no native calls. The 20,000-line quote emitted `phpc_native_2 native`. Adding 40 and 2 returned 42 with `phpc_native_0 native`. Adding one to `PHP_INT_MAX` emitted `phpc_native_0 fallback` and returned the same caught PHP return-type error as FPM. Zero native describes the cart path within this application.

## Measurements

Each block started fresh processes and state. Block one ran FPM then phpc. Block two reversed the servers and the sweep order. Each server finished its block with a sustained four-client mix. The cold observation is the first login from connect through body read, including schema creation, after both listeners opened. Image builds, container startup, readiness and the separate validation run are outside all samples. The filesystem cache was not flushed.

The [clients](fpm/client.py) logged in with new IDs per window and reused front-side HTTP/1.1 connections. Each process warmed up for five complete cycles, then kept one request outstanding at a time. Each sweep window split 1,600 cycles evenly among its clients. Cart and quote cycles each made one request. Mixed cycles made eight in order.

1. Read the cart, add an item, try to add to another user's cart (403), and read the updated count.
2. Price 20,000 lines, trigger integer overflow (422), request a missing page (404), and read the cart again.

Sustained clients finished the cycle in progress at 15 seconds. Every timed response had to match status and exact body without setting a fresh cookie. Each client checked its final cart after timing. The driver records 408, 504 and socket timeouts as timeouts, 429 and 503 as rejections, and other mismatches and transport errors separately. A failed window is saved and stops the comparison.

Request latency runs from the client HTTP call through the last body read. Throughput divides validated responses by the sum of each window's first-send to last-read interval. It includes client checks between requests. Latencies pool individual attempts using nearest ranks. The workload is closed-loop, so a stall also delays the next request. It cannot predict tails at a fixed arrival rate.

Persistent shell observers read cgroup v2 counters before and after each window and roughly every half second during it. CPU deltas bracket the client start and finish barriers, including small synchronization costs. Memory includes charged file pages, tmpfs and observer overhead. Sustained memory is the median of in-window and final `memory.current` samples. Peak is the container lifetime high-water mark from `memory.peak`, including startup and sweep. These are whole-container costs.

## Reproduce

Use Python 3.10+ with assertions enabled, Git, a local Linux Docker Engine with BuildKit and cgroup v2, and a trusted [web SDK](https://nwidart.github.io/phpc/guides/sdk/) for the Docker architecture. Run from the repository root on an otherwise quiet host. The example uses the measured Actions artifact while retained. If it expires, build that revision and record the new archive digest. The driver removes its containers and private image tag. Base images and build cache can remain.

```sh
set -eu
out=$(mktemp -d)
gh run download 50461055049 -R nWidart/phpc \
  -n phpc-web-sdk-aarch64-unknown-linux-gnu -D "$out/sdk"
git init -q "$out/php-src"
git -C "$out/php-src" fetch --depth=1 https://github.com/php/php-src.git \
  7d70f887545452179c543abf44c97d643498f62d
python3 -B benchmarks/web/fpm/test_compare.py
python3 -Bu benchmarks/web/fpm/compare.py "$out/sdk" "$out/php-src" "$out/run.jsonl.gz"
python3 -B benchmarks/web/fpm/report.py "$out/run.jsonl.gz"
```

Append `--verify-only` to the comparison command for the HTTP and trace checks or `--smoke` for a short functional run. Use a fresh output filename each time. The reporting command requires a complete measurement. To recompute the tables without Docker, pass the [committed samples](fpm/samples.jsonl.gz) to [report.py](fpm/report.py). The first JSON line records the builds, HTTP profiles and traces. Each following line contains one window. Each client stores its ID, request tuples (route, status, outcome, monotonic start ns, duration ns) and final cart check. Each reading lists backend, proxy and client counters (CPU µs, current bytes, peak bytes, throttled µs). Load samples list the host's one-, five- and fifteen-minute averages.

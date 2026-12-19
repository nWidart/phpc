# Bytecode loading and HTTP worker handoffs

**Result:** On the mixed cart workload, storing both modules uncompressed raised median throughput from 7,047 to 8,689 requests/s. It won all five pairs and added 64 KiB to the executable. Median loader time fell from 24.29 to 4.46 µs in a separate serial probe. Combining small socket writes alone reached 6,924 requests/s and won only one pair. Prioritize uncompressed hot modules. Keep the existing transport until a change shows a repeatable gain.

**Setup:** 19 December 2026, 09:22–09:24 CET. Driver and server source `8a3421e`, PHP 8.4.29 NTS, Linux arm64 Docker Desktop 29.10.1 with four virtual CPUs on a 16-core Apple M3 Max, 128 GiB, macOS 27.2.1. Host one-minute load ranged from 12.67 to 18.38. Same cart, SQLite database, file sessions and Nginx proxy as the [FPM comparison](fpm.md).

**Status:** Current. All 32,768 diagnostic and 480,000 uninstrumented requests passed. These are measurements of local builds. No compiler, server or storage defaults changed.

## What took time

The baseline spent a median 19.79 µs inside zlib per request. With compression removed, the entire image load took about as long as the original load excluding zlib. The request handoff still took about 20 µs. That interval includes scheduling and decoding. It is not a prediction of what a different socket implementation would save.

Median elapsed time per request in µs with one client and one worker. Loader includes inflate. The last three columns are separate handoff intervals and can overlap.

| Build | Loader | Inflate | Rest of loader | Request | Headers | Completion |
|---|---:|---:|---:|---:|---:|---:|
| Default | 24.29 | 19.79 | 4.42 | 19.58 | 20.42 | 9.79 |
| Raw modules | 4.46 | 0 | 4.46 | 20.21 | 7.63 | 7.21 |
| Joined writes | 24.17 | 19.67 | 4.42 | 19.71 | 20.13 | 9.38 |
| Both | 4.42 | 0 | 4.42 | 19.38 | 7.33 | 7.25 |

Response headers arrived sooner with raw modules even when the transport code stayed identical. Both raw runs showed this effect. A change in when the supervisor wakes relative to the worker could explain it. The clocks do not measure scheduling directly. Joining writes with compression held fixed barely changed the median header interval.

Default serial probe tails in µs. The [samples](fpm/costs.jsonl.gz) and reporting command include every variant. The longest request handoff was 9.78 ms even with one client. Neither the worker container nor the client recorded CPU throttling in these serial windows.

| Interval | p50 | p95 | p99 | Worst |
|---|---:|---:|---:|---:|
| Loader | 24.29 | 42.42 | 51.83 | 97.92 |
| Inflate | 19.79 | 35.92 | 44.33 | 89.96 |
| Request | 19.58 | 33.50 | 45.54 | 9,782.17 |
| Headers | 20.42 | 30.08 | 40.83 | 863.13 |
| Completion | 9.79 | 19.13 | 29.00 | 942.46 |

## What helped under load

Four clients, two workers. Requests per second for each block and the median across blocks. The last column pools all responses and elapsed times, so slow windows carry more weight. Each block contains a fresh run of every build, including FPM.

| Build | 1 | 2 | 3 | 4 | 5 | Median | Pooled |
|---|---:|---:|---:|---:|---:|---:|---:|
| Default | 8,192 | 7,047 | 4,560 | 7,376 | 5,439 | 7,047 | 6,229 |
| Raw modules | 8,460 | 8,689 | 6,649 | 8,990 | 9,010 | 8,689 | 8,252 |
| Joined writes | 7,128 | 6,924 | 6,140 | 7,332 | 5,274 | 6,924 | 6,463 |
| Both | 9,279 | 8,716 | 8,374 | 8,881 | 4,011 | 8,716 | 7,104 |
| PHP-FPM | 8,858 | 9,238 | 9,207 | 9,031 | 7,856 | 9,031 | 8,806 |

- Raw modules improved throughput by a median **23.3%** within each pair, ranging from 3.3% to 65.7%. Backend CPU per request fell in all five pairs. The median of those CPU costs fell from 141.0 to 113.1 µs. Raw modules trailed FPM in four blocks, with a median paired deficit of 4.5%. The magnitude is uncertain on this host.
- With compressed modules, joining writes improved pooled throughput by 3.8% but lost four pairs. Its one win coincided with the slowest default run. With raw modules it changed median paired throughput by just +0.3% and lost 55.5% in block five. There is no reliable transport win here.
- The two slowest windows deserve caution. Default in block three used 64% of one backend CPU and recorded only 6 ms of throttling. Both changes together in block five used 72% and had a 13.20 ms p99. Neither window showed proxy or client throttling. The counters cannot distinguish VM scheduling delays from application waits. All windows remain in the results.

Pooled individual HTTP latency in ms, aggregate backend CPU per request in µs, and median and peak backend cgroup memory in MiB. The expected 403, 404 and 422 statuses each occurred 64,096 times across both experiments. All other responses were 200. No unexpected statuses, rejections, timeouts, transport errors, cookie changes, body mismatches, bad final carts or backend OOM kills occurred.

| Build | p50 | p95 | p99 | Worst | CPU µs | Median MiB | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Default | 0.380 | 1.542 | 3.877 | 33.412 | 144.05 | 19.46 | 25.33 |
| Raw modules | 0.325 | 1.028 | 2.877 | 28.273 | 113.78 | 19.43 | 27.12 |
| Joined writes | 0.372 | 1.314 | 4.230 | 32.124 | 152.59 | 19.39 | 25.45 |
| Both | 0.328 | 1.485 | 5.490 | 32.736 | 126.72 | 19.47 | 27.10 |
| PHP-FPM | 0.280 | 0.906 | 2.718 | 22.398 | 113.11 | 13.09 | 18.33 |

The default executable occupied 26,722,832 bytes and the raw executable 26,788,368. On this two-module fixture, use `phpc build --web --raw-modules` with the same remaining build arguments. For larger applications, test [trace-selected storage](module-storage.md) on representative routes to limit binary growth. This experiment did not measure a general policy for selecting hot modules.

## How the probes work

The [runner](fpm/costs.py) builds disposable variants in a [private Docker stage](fpm/probe/Dockerfile). It uses the same verified Linux arm64 SDK archive, PHP 8.4.29 NTS build, stock FPM, application and two PHP modules as the [FPM study](fpm.md#what-ran). The archive came from [run 50461055049](https://github.com/nWidart/phpc/actions/runs/50461055049) at `c64f772`. Its SHA-256 was `b8db72ed10ccf28152281a390552a500d5a03d7db10ad6243db8f21117ed41f2`. The [build script](fpm/probe/sites.py) pairs the packaged compiler and PHP payload with locally built server archives from `8a3421e` using Rust 1.99.1 and locked release builds. It records each local archive's checksum in the staged SDK. The repository server code and the downloaded archive stay unchanged.

- **Raw modules** adds `--raw-modules` after `--web`. PHP still copies the image into its request arena, verifies the checksum and restores pointers. Both builds retain normal per-request initialization and shutdown.
- **Joined writes** uses a [benchmark-only patch](fpm/probe/patch.py) on both sides of the worker socket. For each nonempty payload up to 1,024 bytes, it copies the 14-byte frame header and payload into a stack buffer and calls `write_all` once. Larger frames and end markers retain the original path. This preserves the wire format and streaming boundaries. A short write can still require multiple system calls.
- Each site passed the original HTTP preflight against FPM, including independent sessions, exact bodies, rejected and persisted writes, matching runtime profiles, zero native cart calls, the native quote and guarded addition with overflow fallback. Debug tracing was off during measurement.

### Serial clocks

One client, one worker, two runs in opposite order, 512 eight-request cycles per run after five warmup cycles. Each variant contributed 8,192 samples. The [clock hooks](fpm/probe/probe.c) use Linux `CLOCK_MONOTONIC` across processes. The supervisor and worker write separate fields in a shared tmpfs mapping. The runner aligns every row with its client sample and verifies the call counts. Each quote loaded two modules and each other request loaded one. The compressed builds inflated each one. The raw builds inflated none.

The loader measurement wraps `zend_file_cache_script_load`. It includes the nested `uncompress` measurement. The request interval starts after worker acquisition just before sending metadata and ends after the worker decodes the request. It includes upload handling on the two small POSTs. The header interval starts when the worker begins sending its response head and ends when the supervisor has parsed it. Completion runs from the worker's completion callback after PHP shutdown to the supervisor recognizing the end frame. It can overlap header handling. These are elapsed times including scheduling and protocol work. They exclude queue wait and do not isolate kernel socket time. The clocks themselves have a cost. Do not sum these medians or subtract them from FPM CPU time.

### End-to-end comparison

The second experiment used binaries without clock hooks. It repeated the [mixed cart workload](fpm.md#measurements) behind Nginx 1.27.5 with four clients, two workers, one CPU and 192 MiB per container. Each window started fresh servers and state. Each client logged in, warmed up for five complete cycles, then sent 600 cycles over persistent HTTP. The five builds rotated by one position per block so each occupied each position once. Each build served 96,000 measured requests. These fixed counts differ from the earlier 15-second windows. The driver ran a fresh FPM control in each block. Servers ran one at a time.

Throughput pools validated responses over summed window wall times from the first send to the last body read. Latencies pool request samples by nearest rank. CPU comes from backend cgroup deltas around each window. Memory includes charged file pages and tmpfs. The median uses in-window and final readings and peak uses the container high-water mark including startup. This local test excludes TLS, remote storage, framework boot, large uploads, large streaming responses and failure recovery. A production transport change needs those checks separately.

## Reproduce

Follow the [original prerequisites and download commands](fpm.md#reproduce) through the php-src fetch. Use an otherwise idle local Linux Docker Engine with cgroup v2 and BuildKit. Allow network access for the pinned Rust image and locked crates during the build. Run from the checkout root with assertions enabled.

```sh
python3 -B benchmarks/web/fpm/test_compare.py
python3 -Bu benchmarks/web/fpm/costs.py "$out/sdk" "$out/php-src" "$out/costs.jsonl.gz"
python3 -B benchmarks/web/fpm/costs.py "$out/costs.jsonl.gz"
```

For offline analysis, pass [the recorded stream](fpm/costs.jsonl.gz) as the sole argument. It uses the [original sample format](fpm.md#reproduce) with one additional array for the diagnostic runs. Each row holds six monotonic timestamps in nanoseconds (send, decoded, reply, headers, completion callback, end), loader and inflate durations in nanoseconds, then loader and inflate counts. The `timed` prefix identifies diagnostic runs. In uninstrumented runs `plain` uses the original writes, `joined` uses the combined writes and the `-raw` suffix selects uncompressed images.

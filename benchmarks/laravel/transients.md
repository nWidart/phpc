# Laravel transient resolution during dispatch and termination

**Result:** Fresh-client throughput rose 9.2% on reusable PHP and 9.6% on the standalone VM, from 4,958 to 5,435 requests/s. Returning clients over TCP gained 5.9%. Worst-case latency did not improve: the slowest returning termination grew from 208 to 676 µs.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0. Reference build at `10d158f`. Busy host.\
**Status:** Current.

The [transients option](https://nwidart.github.io/phpc/guides/composer-builds/#transient-services-and-middleware-termination) improves the warm quote route during both dispatch and termination. It extends an existing constructor plan to resolve one final dependency through the live container and adds a native check for applicable resolution callbacks after construction.

Laravel resolves 15 middleware entries at termination on this route. StartSession is already an instance. The other 14 are constructed again, including those without a terminate method. HandleCors also needs a fresh CorsService. In the first diagnostic run, timers around the 15 make calls accounted for about 32 µs of the 49 µs termination and reset phase. Instrumentation adds overhead. These exploratory figures motivated the optimization and are separate from the matched runs below.

The reference (`all`) is the previous [four options](cookies.md) at `10d158f`. The candidate adds `transients`. Both run Laravel 13.46.0 on PHP 8.4.29 NTS, macOS arm64 with 16 logical CPUs. These are warm, single-worker measurements on one route with array sessions, no database and a busy host. All timed processes passed. Wall time for building, extracting and starting each executable is outside the request timer.

## Fresh clients in process

Twenty alternating rounds, one warmup and 1,000 timed requests per process. Latencies below summarize the 20 process means. Load moved from 26.69 to 30.18. Each column of timings is in µs.

| Build | Requests/s | Median | p95 | Max | Paired wins |
|---|---:|---:|---:|---:|---:|
| Reusable reference | 4,570 | 216.42 | 228.77 | 233.09 | — |
| Reusable candidate | 4,988 | 199.20 | 207.81 | 208.11 | 20/20 |
| Standalone VM reference | 4,958 | 201.81 | 213.19 | 213.69 | — |
| Standalone VM candidate | 5,435 | 183.90 | 192.10 | 193.54 | 19/20 |

Aggregate throughput increased by 9.2% on reusable PHP and 9.6% on the standalone VM. Median paired savings were 16.01 and 15.26 µs respectively. Separate controller argument resolution measurements dropped from 1.612 to 1.288 µs per call. The same container changes affect service resolution outside middleware.

## Returning clients over TCP loopback

Both standalone workers ran with an empty PATH and their original application trees unavailable at the build paths. Two clients alternate encrypted cookie jars. Each worker warms up for four requests. The driver validates every response and both cookie names, and the worker checks the client identities. Twenty alternating rounds of 1,000 requests per build passed. Load moved from 29.36 to 22.40.

| VM worker | Requests/s | Median µs | p95 µs | Max ms | Over 2 ms |
|---|---:|---:|---:|---:|---:|
| Reference | 2,787 | 339.88 | 446.38 | 8.85 | 9 |
| Candidate | 2,952 | 322.21 | 417.71 | 5.74 | 7 |

Throughput includes client validation and rose 5.9%, with 18 wins in 20 rounds. Latencies measure individual send-to-body durations. Both builds had multi-millisecond stalls. The single sequential connection limits what this says about concurrent servers.

## Session diagnostics

Each variant ran ten rounds of 1,000 requests per client pattern using the instrumented reusable build. Order reversed every round. Load moved from 16.66 to 15.50. Individual request timings are in µs. Wins compare the paired process means.

| Pattern and phase | Reference median | Candidate median | Reference p95 | Candidate p95 | Wins |
|---|---:|---:|---:|---:|---:|
| Fresh handle | 164.29 | 157.71 | 217.25 | 204.75 | 10/10 |
| Fresh terminate | 42.96 | 36.75 | 54.04 | 46.33 | 10/10 |
| Fresh total | 212.46 | 199.71 | 286.21 | 263.33 | 10/10 |
| Returning handle | 178.38 | 172.42 | 238.04 | 229.50 | 8/10 |
| Returning terminate | 42.46 | 36.79 | 53.63 | 46.88 | 10/10 |
| Returning total | 226.25 | 214.75 | 308.79 | 290.96 | 9/10 |

The slowest single termination grew from 208 to 676 µs for returning clients. The longest returning request increased from 7.50 to 8.08 ms. The median gains do not guarantee better worst-case latency.

## Reproduce

Use the [framework setup](../../examples/frameworks/README.md) with the standalone macOS toolchain and Python 3.9+. Set `app` to the installed Laravel fixture. Run from the repository root. The worker's variable-root includes produce two discovery warnings. Composer packages both bootstrap files. Preflights verify VM loads, native application calls, history writes, encrypted envelopes and exact transient traces.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
compiler=target/release/phpc
bench=benchmarks/laravel
cp -R "$app" "$out/worker-app"
cp "$bench/worker.php" "$out/worker-app/"
for mode in all transients; do
    flags=actions,session,cookies,history
    if [ "$mode" = transients ]; then flags="$flags,transients"; fi
    "$compiler" build --composer --laravel-http="$flags" "$app/request.php" "$out/$mode"
    "$compiler" standalone --composer-vm --laravel-http="$flags" "$app/request.php" "$out/vm-$mode"
    "$compiler" standalone --composer-vm --laravel-http="$flags" "$out/worker-app/worker.php" "$out/worker-$mode"
done
mv "$out/worker-app" "$out/source-unavailable"
python3 "$bench/session.py" "$out/all" --compare "$out/transients" --rounds 10 > "$out/timing.json"
python3 "$bench/paired.py" --stock "$app" --all "$out/all" "$out/vm-all" \
    --transients "$out/transients" "$out/vm-transients" > "$out/full.json"
python3 "$bench/loopback.py" --vm-pair "$out/worker-all" "$out/worker-transients" \
    --compare-transients --rounds 20 > "$out/tcp.json"
~~~

The [termination probe](check_termination.php) compares 32 lines against stock Laravel. It tests construction order, singleton reuse, changes during termination, callbacks registered by a constructor, late class aliases, exceptions, recovery and custom framework classes. The paired preflight also checks the constructor trace when a dependency factory throws. The initial dispatch warms the scope map. Each termination has 15 native callback checks that take the shortcut. Each warm dispatch adds 16 including the injected pricing service.

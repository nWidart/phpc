# Controller arguments and session processing

**Result:** Session specialization gave the clear gain: the standalone VM rose from 4,461 to 4,770 requests/s (+6.9%), and 4,782 with actions too. Controller argument resolution fell from 2.953 to 1.638 µs in isolation, but actions alone changed full-route throughput by only +0.1% to +1.3%. Over loopback the combined build had more requests above 2 ms in the first run (22 vs 5).\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0, Carbon 3.15.2. Baseline HTTP build from `3c2908e`.\
**Status:** Current.

The [HTTP build](https://nwidart.github.io/phpc/guides/composer-builds/#experimental-laravel-http) already specializes service construction and middleware lists. This experiment separates two further changes. The compiler generates an argument list for eligible controllers and lets the container supply both arguments. Session mode specializes two cookie expiry calculations and the empty flash-data case. These paths run under Zend. The middleware list helper and the two application arithmetic methods run in native code in every variant.

## Reproduce

Use the [framework setup prerequisites](../../examples/frameworks/README.md), Python 3.9+ and the macOS standalone toolchain. All variants must come from the same fixture, with the session reset in the request loop.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
for mode in base actions session both; do
    case "$mode" in
        base) flag=--laravel-http ;;
        actions) flag=--laravel-http=actions ;;
        session) flag=--laravel-http=session ;;
        both) flag=--laravel-http=actions,session ;;
    esac
    target/release/phpc build --composer "$flag" "$app/request.php" "$out/$mode"
    target/release/phpc standalone --composer-vm "$flag" "$app/request.php" "$out/vm-$mode"
done
target/release/phpc build --composer --laravel-di "$app/request.php" "$out/di"
python3 benchmarks/laravel/paired.py --stock "$app" --base "$out/base" "$out/vm-base" \
    --actions "$out/actions" "$out/vm-actions" --session "$out/session" "$out/vm-session" \
    --both "$out/both" "$out/vm-both" > "$out/paired.json"
python3 benchmarks/laravel/loopback.py --stock "$app" --di "$out/di" \
    --http "$out/base" --both "$out/both" > "$out/socket.json"
for mode in base both; do
    python3 benchmarks/laravel/session.py "$out/$mode" > "$out/profile-$mode.json"
done
~~~

Check the exit status and `failed` field before interpreting a run. Raw process means in the paired output are in nanoseconds per operation. The scripts use private state and temporary application keys.

## What the tests exercise

- The [paired driver](paired.py) checks status, final JSON, native methods, HTTP dispatch and termination, VM dispatcher loading, action plans and all three session shortcuts outside the timed samples. It compares four reusable builds with stock PHP on [action injection](check_actions.php), [replaced signatures](check_signature.php), [middleware changes](check_middleware.php), [cookie recovery](check_cookies.php) and [session behavior](check_session.php). Timeouts and unexpected traces fail the run.
- The [argument diagnostic](parameters.php) binds to the protected dispatcher method after a real warmup. It calls that method 10,000 times per process, including live container resolution and transient construction. Full requests use a separate process and one untimed request. Each timed process handles 1,000 sequential GETs with fresh sessions, the full web stack, termination and an in-memory attribute reset. It does not include startup or network time.
- The [session diagnostic](session.php) uses instrumented middleware subclasses. It validates every response and persisted session, decrypts both cookies and checks their values outside the timer. Fresh clients have no incoming cookies. Returning clients alternate two independent cookie jars. The handler stores JSON in memory. Garbage collection uses Laravel's default lottery. Sub-phase timers are nested and should not be added together.
- The [loopback test](loopback.py) measures a separate, fixed HTTP/1.1 driver with returning clients. It includes header serialization, transport, client parsing and cookie decryption. It uses reusable PHP builds, a single worker, one TCP connection and two alternating cookie jars. It does not establish safety for arbitrary long-running applications.

## Matched full-route results

macOS arm64, PHP 8.4.29 NTS, Laravel 13.46.0 and Carbon 3.15.2. The baseline uses the prior HTTP build from `3c2908e`. Every PHP variant uses the same installed application with fresh sessions. One-minute load fell from 31.41 to 19.69 on 16 logical CPUs. All 160 full-route and 80 isolated argument-resolution launches passed. Each row summarizes 20 process means, with rotating order and reversal in adjacent rounds. P95 is the second slowest process mean. These are warm in-process times.

| Build | Requests/s | Median µs | P95 µs | Max µs | Wins vs baseline |
|---|---:|---:|---:|---:|---:|
| Reusable HTTP | 4,149 | 241.52 | 247.23 | 251.69 | — |
| + actions | 4,153 | 238.75 | 256.55 | 267.12 | 12/20 |
| + session | 4,413 | 224.43 | 235.98 | 254.49 | 19/20 |
| + both | 4,464 | 222.50 | 229.36 | 241.99 | 19/20 |
| Standalone VM HTTP | 4,461 | 223.85 | 232.72 | 232.78 | — |
| + actions | 4,520 | 220.70 | 229.06 | 238.73 | 13/20 |
| + session | 4,770 | 208.03 | 218.88 | 223.67 | 20/20 |
| + both | 4,782 | 205.35 | 211.60 | 267.35 | 19/20 |

Controller argument resolution fell from a median 2.953 µs to 1.638 µs in isolation. Actions won all 20 diagnostic pairs. With only actions enabled, full-route aggregate throughput changed by +0.1% for the reusable build and +1.3% for the VM. That small difference varied across runs. Session specialization alone delivered +6.4% and +6.9% respectively. The combination reached +7.6% and +7.2%. Its worst VM process mean was 267.35 µs, above the baseline maximum. The session flag has the stronger evidence for this workload.

Cookie expiry is sensitive to non-default regex limits. With `pcre.backtrack_limit=1` the installed Carbon interval parser left a regex error and a zero delay for a 7,200-second input. An early prototype added the full delay. The measured build leaves custom limits to Carbon, and the differential test checks the resulting delay and regex state. The other frozen-clock probes cover a leap day, fractional seconds, DST transitions, a custom Laravel date factory, expiry on close and changing lifetimes.

## Session phases

Each instrumented build ran six alternating rounds of 1,000 requests per client pattern, all successful. These are individual request medians in µs. Load moved from 17.05 to 16.65 for the baseline, then to 15.79 for the combined build. Each phase includes its own instrumentation overhead.

| Phase | Fresh HTTP | Fresh combined | Returning HTTP | Returning combined |
|---|---:|---:|---:|---:|
| Session lookup and startup | 6.87 | 6.75 | 7.50 | 7.54 |
| Track previous URL | 6.67 | 6.38 | 6.71 | 6.50 |
| Session cookie including expiry | 9.71 | 5.00 | 9.71 | 5.08 |
| Expiry within session cookie | 7.75 | 3.21 | 7.79 | 3.27 |
| Save session | 7.17 | 4.50 | 7.33 | 4.58 |
| Encrypt response cookies | 12.00 | 11.92 | 11.83 | 11.75 |
| Decrypt incoming cookies | 0.50 | 0.50 | 14.29 | 14.25 |
| Full lifecycle | 233.96 | 216.81 | 248.33 | 231.23 |

The cookie timer covers session cookie construction. The analogous XSRF expiry runs separately inside forgery protection. Neither path bypasses cookie encryption, authentication or token generation.

## Returning clients over loopback

Both runs used 12 rounds of 1,000 requests per build with four warmups per worker. The driver validates every response and the worker checks the identities of the two alternating clients. All 96 worker samples passed across the two runs, including the stock and DI controls. Throughput includes client validation. Latencies below are individual send-to-body durations. One-minute load moved from 19.69 to 17.05 in the first run and from 14.53 to 12.36 in the repeat.

| Run | Reusable build | Requests/s | Median µs | P95 µs | Max ms |
|---|---|---:|---:|---:|---:|
| Initial | HTTP | 2,307 | 400.58 | 600.54 | 2.57 |
| Initial | Both | 2,314 | 382.92 | 606.79 | 25.26 |
| Repeat | HTTP | 2,316 | 399.38 | 590.33 | 2.58 |
| Repeat | Both | 2,438 | 377.50 | 573.46 | 2.96 |

The combined build improved median latency in both runs. Aggregate throughput rose by only 0.3% in the first run, winning eight pairs. The combined build had 22 requests above 2 ms compared with five on the baseline. The worst stall prompted a complete repeat. All samples were retained. In the repeat the combined build won every pair and gained 5.3%. The cause of the stalls remains unresolved. These results do not establish a consistent tail-latency improvement.

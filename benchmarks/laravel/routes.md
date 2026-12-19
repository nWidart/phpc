# Laravel route matching, binding and exceptions

**Result:** With 128 added routes, the routes option raised live-table kernel throughput 11.4% and 11.8% in two runs and won all 24 kernel pairs. A live 404 search dropped from 54.58 to 26.54 µs. Small-table TCP throughput fell in both runs (−1.0% and −3.2%), and compiled TCP results changed direction.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0.\
**Status:** Current.

The [routes option](https://nwidart.github.io/phpc/guides/composer-builds/#route-matching) specializes the staged PHP. It reduces work on long route scans and during alternate HTTP method checks. It leaves the binding and exception handlers in Laravel.

The [fixture](routes.php) sends seven GETs in a fixed cycle to a warm Laravel 13.46.0 kernel with the normal global middleware and web group. It covers the existing quote controller, a late static endpoint, a parameterized route with an explicit SKU binder and implicit string-backed enum, an invalid enum, a second successful binding with SKU `0`, a missing path and a POST-only path. Three requests in seven return errors. This deliberately stresses failure paths. A production workload with fewer misses or many early matches may see much less benefit.

The [driver](routes.py) compares two standalone VM executables on macOS arm64 with PHP 8.4.29 NTS and 16 logical CPUs. Both use `actions,session,cookies,history,transients`. Only the candidate adds `routes`. The small table has five GET candidates including the benchmark endpoints. The larger cases add 128 catalog entries, alternating literal and parameterized paths.

* **Live** uses Laravel's ordinary RouteCollection.
* **Compiled** calls Laravel's own `compile()` and `setCompiledRoutes()` at boot before measuring. This exercises Symfony's compiled matcher and Laravel's alternate-method scans. It excludes Artisan cache creation, persistence, closure serialization and loading a cache file.
* **Kernel** times fresh request construction, handling, termination and clearing the array session for a new client. Status, decoded JSON and Allow checks run outside that timer.
* **TCP** runs one worker on an inherited loopback HTTP/1.1 socket with sequential requests and no incoming cookies. Latency runs from send through body read. Throughput also includes the client checks and request preparation. The worker accepts only the expected sequence.

## Where the time went

Separate diagnostics call the route collection directly. Times below are medians in µs over 500 warm cycles per build, one process each in the first run. Match includes path binding on hits and alternate method checks and throwing on a miss. The independent rebind timing repeats part of match. Substitution runs the explicit and implicit binders. Exception time measures reporting and rendering the caught exception. These samples exclude the full middleware stack.

| Phase with 128 added routes | Stock PHP | Reference VM | Routes VM |
|---|---:|---:|---:|
| Live early match | 5.46 | 4.83 | 3.96 |
| Live late static match | 32.38 | 30.38 | 15.54 |
| Live parameterized match | 30.71 | 28.92 | 14.83 |
| Live 404 search | 57.79 | 54.58 | 26.54 |
| Live 405 search | 60.08 | 56.50 | 27.54 |
| Live rebind of the matched path | 0.92 | 0.83 | 0.83 |
| Live SKU and enum substitution | 3.71 | 3.46 | 3.46 |
| Live invalid enum report and render | 14.06 | 12.50 | 12.54 |
| Live missing path report and render | 13.00 | 11.29 | 11.33 |
| Compiled parameterized match | 12.54 | 11.46 | 11.29 |
| Compiled 404 search | 64.12 | 61.71 | 39.02 |
| Compiled 405 search | 66.42 | 63.58 | 41.54 |

Symfony already handled compiled hits efficiently. On misses Laravel still constructs the candidate list for other verbs, including HEAD for these GET requests. Filtering rejected paths and simplifying those lists reduced the cost before the exception handler ran.

## Full requests

Both runs use 12 pairs per table and transport. Build order alternates and table order rotates every two rounds. Each process warms up for one complete cycle. Wins compare total time within each pair. The first run used 100 measured cycles per process and the repeat used 200. One-minute load moved from 17.55 to 12.67 in the first run. The repeat moved from 15.81 to 13.30. Across both runs all 302,400 timed requests passed. Percentiles summarize individual requests pooled across the seven endpoints.

| First run | Reference req/s | Routes req/s | Change | Wins | Reference median / p95 / max (µs) | Routes median / p95 / max (µs) | Over 2 ms, ref / routes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Small live, kernel | 6,473 | 6,524 | +0.8% | 7/12 | 164.8 / 200.0 / 1,578.1 | 164.4 / 199.2 / 528.0 | 0 / 0 |
| Small live, TCP | 3,374 | 3,341 | −1.0% | 6/12 | 291.5 / 396.1 / 8,157.2 | 292.5 / 393.8 / 9,901.0 | 5 / 5 |
| Large live, kernel | 5,298 | 5,901 | +11.4% | 12/12 | 188.6 / 231.0 / 4,650.0 | 176.3 / 214.3 / 647.5 | 2 / 0 |
| Large live, TCP | 3,041 | 3,192 | +5.0% | 10/12 | 317.8 / 411.8 / 10,057.6 | 307.5 / 398.8 / 8,422.2 | 3 / 3 |
| Large compiled, kernel | 5,329 | 5,682 | +6.6% | 11/12 | 179.1 / 228.1 / 8,141.8 | 175.8 / 218.0 / 640.5 | 4 / 0 |
| Large compiled, TCP | 3,122 | 3,072 | −1.6% | 5/12 | 306.4 / 404.1 / 2,110.3 | 310.0 / 428.0 / 9,031.4 | 1 / 2 |

| Repeat | Reference req/s | Routes req/s | Change | Wins | Reference median / p95 / max (µs) | Routes median / p95 / max (µs) | Over 2 ms, ref / routes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Small live, kernel | 6,455 | 6,450 | −0.1% | 6/12 | 164.8 / 201.9 / 4,427.0 | 164.5 / 200.3 / 10,295.1 | 1 / 2 |
| Small live, TCP | 3,690 | 3,571 | −3.2% | 4/12 | 271.3 / 350.0 / 6,540.4 | 279.3 / 363.7 / 9,246.2 | 4 / 4 |
| Large live, kernel | 5,323 | 5,951 | +11.8% | 12/12 | 187.4 / 227.7 / 8,551.2 | 175.5 / 208.7 / 1,256.7 | 5 / 0 |
| Large live, TCP | 3,031 | 3,338 | +10.1% | 11/12 | 317.6 / 417.8 / 8,619.5 | 298.1 / 373.7 / 2,861.3 | 7 / 3 |
| Large compiled, kernel | 5,432 | 5,797 | +6.7% | 12/12 | 176.4 / 221.5 / 7,636.3 | 174.3 / 210.3 / 645.3 | 3 / 0 |
| Large compiled, TCP | 3,199 | 3,233 | +1.1% | 7/12 | 300.4 / 376.0 / 8,020.9 | 301.0 / 384.8 / 3,550.9 | 6 / 2 |

The larger live table won all 24 kernel pairs and 21 of 24 socket pairs. On the repeat, median kernel time on the parameterized endpoint fell from 192.1 to 178.2 µs and the missing route fell from 147.1 to 117.6 µs. The early quote stayed close at 182.8 and 182.3 µs. Both compiled runs improved kernel throughput, with gains concentrated on 404 and 405 responses. The compiled TCP results changed direction. Small-table TCP throughput fell in both runs. The option remains experimental.

## Reproduce

Use the [framework setup](../../examples/frameworks/README.md), Python 3.9+ and the macOS standalone tools. Set `app` to the clean Laravel installation and run from the repository root.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
bench=benchmarks/laravel
cp -R "$app" "$out/site"
cp "$bench/routes.php" "$out/site/"
flags=actions,session,cookies,history,transients
for mode in base candidate; do
    if [ "$mode" = candidate ]; then flags="$flags,routes"; fi
    target/release/phpc standalone --composer-vm --laravel-http="$flags" \
        "$out/site/routes.php" "$out/$mode"
done
mv "$out/site" "$out/hidden"
python3 "$bench/routes.py" "$app" "$out/base" "$out/candidate" > "$out/first.json"
python3 "$bench/routes.py" "$app" "$out/base" "$out/candidate" --cycles 200 > "$out/repeat.json"
~~~

The two variable-root includes produce discovery warnings. Both bootstrap files are packaged. The VM runs use an empty PATH. Before timing, the driver checks the stock responses, native quote calls, route scan counts and VM module traces. Each JSON result contains raw samples, per-case percentiles, maxima, stalls over 2 ms and load. Inspect `failed` and the exit code before using it.

For differential checks against a reusable build, run the following with a private application key and a separate state directory per process.

~~~sh
target/release/phpc build --composer --laravel-http="$flags" "$app/request.php" "$out/reusable"
export APP_KEY="$(php -n -r 'echo "base64:",base64_encode(random_bytes(32));')"
for check in check_routes check_failures; do
    PHPC_STATE_DIR="$out/$check-stock" php -n "$bench/$check.php" "$app" > "$out/$check.stock"
    PHPC_STATE_DIR="$out/$check-test" php -n -d "extension=$out/reusable/native.so" \
        "$bench/$check.php" "$out/reusable/app" > "$out/$check.test"
    cmp "$out/$check.stock" "$out/$check.test"
done
~~~

[Route checks](check_routes.php) cover ordering, fallback, encoded URLs, domains, live mutations and overrides. [Failure checks](check_failures.php) use in-memory model resolution and assert binding order, middleware effects, custom report and render hooks, the Allow header and recovery across repeated requests.

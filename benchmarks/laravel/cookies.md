# Laravel encrypted cookies and URL history

**Result:** Each targeted phase got faster: decrypting both cookies took 13.50 µs vs 14.21 µs, and URL tracking 5.63 µs vs 6.50 µs. Whole requests gained little: fresh-client VM throughput rose from 4,723 to 4,813 requests/s. Over TCP, throughput improved by about 1%, with no consistent tail improvement.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0, Carbon 3.15.2. Reference request builds from `ab41bf0`. Busy host.\
**Status:** Current.

The reference build (`both`) enables controller actions and session specialization. The candidate (`all`) adds the [encrypted envelope codec and history writes](https://nwidart.github.io/phpc/guides/composer/#cookie-encoding-and-url-history). Both use the complete web middleware stack. Only the JSON processing around Laravel encryption runs in new native code. The history writes are generated PHP. No keys, cookie prefixes or encrypted responses are cached.

## Reproduce

Use the [framework setup](../../examples/frameworks/README.md) with PHP 8.4, Python 3.9+ and the [macOS standalone tools](https://nwidart.github.io/phpc/guides/executable/#macos-launcher). Set `app` to the freshly installed Laravel directory. Run from the repository root. The socket worker is a test adapter for one connected socket with a fixed GET and two alternating clients.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
compiler=target/release/phpc
bench=benchmarks/laravel
cp -R "$app" "$out/worker-app"
cp "$bench/worker.php" "$out/worker-app/"
for mode in both all; do
    flags=actions,session
    if [ "$mode" = all ]; then flags="$flags,cookies,history"; fi
    "$compiler" build --composer --laravel-http="$flags" "$app/request.php" "$out/$mode"
    "$compiler" standalone --composer-vm --laravel-http="$flags" "$app/request.php" "$out/vm-$mode"
    "$compiler" standalone --composer-vm --laravel-http="$flags" "$out/worker-app/worker.php" "$out/worker-$mode"
done
mv "$out/worker-app" "$out/source-unavailable"
python3 "$bench/check_encryption.py" --stock "$app" --build "$out/all" --native
python3 "$bench/session.py" "$out/both" --compare "$out/all" --rounds 10 > "$out/timing.json"
python3 "$bench/paired.py" --stock "$app" --both "$out/both" "$out/vm-both" \
    --all "$out/all" "$out/vm-all" > "$out/full.json"
python3 "$bench/loopback.py" --vm-pair "$out/worker-both" "$out/worker-all" \
    --rounds 20 > "$out/standalone.json"
"$compiler" build --composer --laravel-di "$app/request.php" "$out/di"
"$compiler" build --composer --laravel-http "$app/request.php" "$out/http"
python3 "$bench/loopback.py" --stock "$app" --di "$out/di" --http "$out/http" \
    --both "$out/both" --all "$out/all" --rounds 20 > "$out/socket.json"
~~~

The worker's two variable-root includes produce discovery warnings. Both bootstrap files are packaged by Composer discovery. The embedded worker resolves them relative to its own directory. The VM test uses an empty PATH and requires module load traces for Encrypter and Store. Each candidate worker must pack two envelopes per request, unpack two per returning request and write both history fields. Preflights check those counts outside the timers. The first two visits establish separate sessions. The next two replay their cookies before timing starts. Each worker verifies session and token continuity, and the client validates every response and both cookie names.

The [interoperability test](check_encryption.py) exchanges cookies between independent stock and compiled PHP processes in both directions. It checks rotation, wrong names, nested values, modified MACs and ciphertext, fresh IVs, exclusions and cookie attributes. A separate trace checks the compact serialized round trip and fallback for legacy envelopes, reordered fields, extra metadata, large values, GCM and subclasses. [History checks](check_history.php) compare 34 output lines including trusted proxies, skipped requests, unexpected parent values and overridden stores. The [paired runner](paired.py) compares that output against stock PHP. The previous and new builds use fresh private state and runtime keys.

## Warm measurements

macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0 and Carbon 3.15.2. The reference request builds were from `ab41bf0`. Both standalone socket workers were built with the same compiler using the two flag sets. All timed launches passed. Compare within each pair. The host was busy and these small differences can vary with load.

### Returning client phases

Individual request times in µs, ten rounds of 1,000 requests per pattern per build. The [instrumented runner](session.py) reverses order every round. Validation is outside the timers. The session backend is an array. The one-minute load moved from 36.60 to 33.38.

| Phase | Reference median | Candidate median | Reference p95 | Candidate p95 | Faster rounds by mean |
|---|---:|---:|---:|---:|---:|
| Decrypt both cookies | 14.21 | 13.50 | 18.67 | 17.50 | 9/10 |
| Encrypt both cookies | 11.71 | 11.08 | 15.50 | 14.54 | 10/10 |
| Track URL and route | 6.50 | 5.63 | 8.63 | 7.42 | 10/10 |
| Full returning request | 229.88 | 228.75 | 331.75 | 330.21 | 6/10 |
| Full fresh request | 214.46 | 212.17 | 315.46 | 304.38 | 6/10 |

Worst returning requests took 3.48 ms and 1.71 ms respectively. The three individual phase improvements were more repeatable than the difference in total time. The incoming phase with no cookies stayed at 0.50 µs.

### Fresh clients in process

Twenty rounds of 1,000 requests per variant, one warmup. The percentiles and maxima summarize process means in µs. The load moved from 31.67 to 23.05. This workload includes response encryption and URL tracking. Incoming requests have no cookies.

| Build | Requests/s | Median | p95 | Max | Paired wins |
|---|---:|---:|---:|---:|---:|
| Reusable reference | 4,412 | 224.07 | 234.64 | 260.31 | — |
| Reusable candidate | 4,480 | 220.71 | 227.31 | 252.28 | 16/20 |
| VM reference | 4,723 | 208.63 | 234.22 | 238.86 | — |
| VM candidate | 4,813 | 205.48 | 212.56 | 231.39 | 13/20 |

### Returning clients over TCP loopback

Twenty rounds of 1,000 requests per variant. Throughput includes client validation. Latencies are individual send-to-body times. The reusable run included stock, DI and HTTP controls. The load moved from 22.16 to 30.59.

| Build | Requests/s | Median µs | p95 µs | Max ms | Over 2 ms | Paired wins |
|---|---:|---:|---:|---:|---:|---:|
| Reusable reference | 2,430 | 379.15 | 570.63 | 3.22 | 4 | — |
| Reusable candidate | 2,454 | 376.33 | 558.00 | 4.17 | 9 | 13/20 |
| VM reference | 2,845 | 337.96 | 417.46 | 3.93 | 2 | — |
| VM candidate | 2,869 | 335.67 | 410.29 | 1.17 | 0 | 13/20 |

The separate VM run had lower load, moving from 15.48 to 13.18. Within each run, throughput improved by about 1% on reusable PHP and 0.8% on standalone. The reusable candidate had more stalls above 2 ms and the standalone candidate had fewer. The measurements do not establish a consistent tail improvement. One fixed route with array sessions, one sequential connection and no database cannot predict production throughput.

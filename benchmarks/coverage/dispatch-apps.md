# Zend dispatch across Composer applications

**Result:** On Apple Silicon, switching matched GCC builds from CALL to HYBRID with global registers cut warm Laravel JSON time from 369.69 to 276.51 µs per request. Symfony Console went from 13.32 to 9.46 µs per command. HYBRID won all 120 warm pairs across five workloads. Fresh processes saw much smaller and less consistent differences. PSR-7 launch time rose from 10.70 to 10.86 ms. The strongest case for a GCC SDK is repeated PHP execution.

**Setup:** Measured on 2026-12-19 with driver `a62135f` and release compiler `9bf972a` on a 16-core Apple M3 Max, macOS 27.2.1 arm64, PHP 8.4.29 NTS, GCC 16.2.0 and Apple Clang 21.0.0. The installed fixtures use Laravel 13.46.0 on the v13.11.0 skeleton, Symfony Console and DependencyInjection 7.4.27, Monolog 3.14.0 and Guzzle PSR-7 3.7.0. One-minute load fell from 38.55 to 26.29 during the timed rounds. Treat small launch differences as inconclusive on this busy machine.

**Status:** Current. All 44 preflights and 1,056 timed processes passed. The experiment leaves SDK defaults unchanged. It covers local CLI programs and in-process requests on one Mac. Release SDK packaging, network throughput, database-backed sessions and other platforms remain untested here.

## Warm execution

Each cell shows p50 / nearest-rank p95 / maximum in **µs per operation** over 24 batch averages. The last column gives the median of the 24 paired time reductions from GCC CALL to GCC HYBRID. A batch maximum cannot identify the slowest individual request.

| Workload | GCC CALL | GCC HYBRID | Clang CALL | Stock PHP | Time saved |
|---|---:|---:|---:|---:|---:|
| Laravel JSON | 369.69 / 382.65 / 388.21 | 276.51 / 286.87 / 289.20 | 399.55 / 413.65 / 420.09 | 287.67 / 292.73 / 308.08 | 24.9% |
| Laravel Blade | 383.82 / 389.30 / 402.91 | 288.75 / 303.38 / 310.35 | 414.02 / 427.54 / 441.49 | 329.34 / 348.81 / 362.12 | 24.6% |
| Symfony Console | 13.32 / 13.67 / 13.77 | 9.46 / 9.68 / 9.71 | 15.50 / 15.70 / 15.75 | 10.38 / 10.74 / 10.74 | 29.3% |
| Monolog | 10.02 / 10.39 / 10.41 | 7.34 / 7.58 / 7.65 | 10.93 / 11.34 / 11.42 | 7.80 / 8.07 / 8.16 | 26.7% |
| Guzzle PSR-7 | 19.47 / 20.29 / 20.77 | 14.72 / 15.05 / 15.07 | 20.79 / 21.67 / 22.06 | 15.32 / 16.01 / 16.51 | 25.5% |

## Fresh processes

Each cell shows p50 / p95 / maximum in **ms per launch** over 24 processes. The last column gives the median paired change in time for GCC HYBRID versus GCC CALL and the number of faster launches. Negative means faster.

| Workload | GCC CALL | GCC HYBRID | Clang CALL | Stock PHP | Change and wins |
|---|---:|---:|---:|---:|---:|
| Laravel JSON | 38.36 / 40.75 / 40.98 | 37.79 / 39.72 / 40.33 | 38.62 / 40.90 / 41.41 | 115.80 / 125.41 / 129.27 | -1.4% (17/24) |
| Laravel Blade | 38.48 / 40.36 / 43.43 | 38.00 / 39.97 / 40.64 | 38.82 / 41.07 / 44.05 | 113.08 / 120.67 / 123.06 | -1.2% (18/24) |
| Symfony Console | 15.28 / 15.57 / 21.26 | 14.95 / 16.63 / 18.25 | 15.04 / 16.21 / 18.08 | 69.46 / 75.55 / 78.27 | -1.2% (14/24) |
| Monolog | 10.33 / 11.55 / 11.68 | 10.15 / 11.30 / 11.68 | 10.48 / 11.49 / 12.03 | 58.02 / 62.80 / 63.89 | -1.4% (13/24) |
| Guzzle PSR-7 | 10.70 / 15.71 / 17.48 | 10.86 / 12.46 / 12.65 | 10.86 / 12.61 / 15.32 | 58.60 / 64.05 / 64.09 | +1.2% (11/24) |
| Artisan list | 46.26 / 48.58 / 49.91 | 45.31 / 48.08 / 52.74 | 47.05 / 48.41 / 52.35 | 131.05 / 140.17 / 156.59 | -2.1% (21/24) |

## Interpretation

- **Repeated work.** The effect extends beyond parsing. Compared with the existing Apple Clang SDK, HYBRID saved a paired median of 29.9–38.8% across the five warm cases. GCC CALL alone also improved all five warm medians over Clang. Use the GCC pair to isolate the change in PHP's register configuration.
- **Stock PHP.** HYBRID finished ahead of stock in 116 of 120 warm pairs. The paired median savings ranged from 3.3% for JSON to 11.5% for Blade. The Blade paths use different view caches. Homebrew also has a different extension set. These are whole-application comparisons, and the large launch advantage over Homebrew was already present with CALL.
- **Launch costs.** Artisan improved in 21 pairs but its worst launch rose from 49.91 to 52.74 ms. Symfony's p95 rose from 15.57 to 16.63 ms. PSR-7 lost 13 pairs while its worst launch fell from 17.48 to 12.65 ms. Artisan's 2.1% reduction was the largest median paired launch change in either direction.
- **Binary size.** The HYBRID binaries added 16,272–32,784 bytes over GCC CALL and about 1.08 MB over the existing Clang SDK. The Laravel HTTP executable grew from 51,709,864 to 51,726,136 bytes between the GCC builds. The next check is whether the release SDK can produce these gains while preserving relocation and system-only dependencies for web applications.

## What ran

The [driver](dispatch_apps.py) compares Homebrew PHP under `php -n` with three embedded builds of each application. The earlier [PHP-Parser study](zend-dispatch.md) describes the two GCC configurations. The matched pair changes PHP's global register setting, which also changes Zend's opcode dispatcher from CALL to HYBRID. Both effects are included. The Apple Clang SDK uses CALL. Comparisons with Clang or stock PHP include other compiler, packaging and extension differences.

The driver checks GCC identities, configure arguments and generated PHP headers apart from the installation prefix and global register switch. All SDK CLIs must load the same modules. It checks the CLI's VM kind and the first indirect branch in each CLI and linked interpreter with `llvm-objdump`. It also verifies code signatures, checks linked libraries against system paths, compares native selections, then removes the build trees and generated Blade files. The stock control retains a separate installation. The measurements use empty `PATH`, separate private state per runtime and case, external temporary keys and identical terminal dimensions. No JIT, web server, tuning flags or training profiles are involved.

### Timing boundaries

A fresh measurement covers starting a process, booting the application, completing one operation and collecting output through exit. Each case has an untimed preflight that primes its state. OS caches are retained. The warm measurement uses PHP's monotonic clock inside a new process per batch. It excludes process startup, application setup, warmup and final output, and includes the per-pass correctness checks.

- **Laravel** boots the [quote application](../../examples/frameworks/README.md) with all routes and middleware intact. Warm batches discard one request and time 200. Each request creates a fresh GET, invokes the HTTP kernel, terminates it, flushes array-session attributes and checks status and the body after trimming trailing whitespace. Both injected pricing and controller adjustment run natively. Blade uses a [precompiled view](../../examples/templates/README.md) in embedded builds and Laravel's ordinary view cache in the stock control. The separate `artisan list --no-ansi` case runs once per process without a native call.
- **[Symfony Console](dispatch/symfony.php)** compiles the service container and resolves a command through dependency injection. Warm batches reuse the application and command, creating new input and buffered output for 1,000 dispatches after five warmups. Each invokes the native pricing method.
- **[Monolog](dispatch/monolog.php)** reuses a logger with a message processor and formatter. Each pass resets a memory stream, filters a debug message, logs and verifies two import records, and calls the native row counter twice. Warm batches time 4,000 passes after five warmups. No disk logging is included.
- **[Guzzle PSR-7](dispatch/psr7.php)** parses a range request, rejects a private path with 404, constructs a 206 response and checks the serialized headers and body. Each pass calls the native remaining-byte helper once. Warm batches time 2,000 passes after five warmups. There is no network I/O.

For each case, the four runtimes rotate through a balanced order. Each runtime occupies each position six times and follows each other runtime six times. The harness rotates the first case across rounds and runs all processes sequentially. Native and VM traces run only in separate preflights. The harness checks the exact native sequence including warmups, a representative vendor module and the number of compiled quote views. It rejects unexpected stderr, fallback during preflight, timeouts, nonzero exits, incorrect durations, mismatched output and runtime Blade compilation in the embedded cases. Artisan must match the complete stock listing. The [raw data](dispatch-apps-samples.json) includes binary and output hashes, load, sample order, nanoseconds and paired statistics.

## Reproduce

On Apple Silicon, follow the [SDK build steps](zend-dispatch.md#reproduce) for the private Clang, GCC CALL and GCC HYBRID installations under `target`. Retain the configure logs. Use the same PHP version on PATH. With a populated Composer cache, run the following from the repository root. The [framework setup](../../examples/frameworks/setup.sh) needs a fresh output directory.

~~~sh
set -eu
cargo build --release --locked
export COMPOSER_DISABLE_NETWORK=1
examples/frameworks/setup.sh "$PWD/target/apps"
composer install --working-dir=benchmarks/coverage/apps \
  --prefer-dist --no-dev --no-plugins --no-scripts --no-interaction
python3 -B -m unittest discover -s benchmarks/coverage
python3 -B benchmarks/coverage/dispatch_apps.py target/apps \
  --clang target/clang/install --call target/call/install \
  --hybrid target/hybrid/install --rounds 24 > target/dispatch-apps.json
~~~

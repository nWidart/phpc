# Held-out Composer call profiles

**Result:** Training on domestic shipping alone slowed warm two-rate quotes by 10.4% against the default build, from 42.15 to 46.52 µs per request. Stock PHP took 51.09 µs. The profiled build lost all 30 pairs on that route. Domestic-only quotes moved from 41.61 to 41.43 µs, within the variation seen on controls. We found no clear gain from profiling. Include infrequent but expensive routes in training before relying on this selection rule.

**Setup:** On 2026-12-18 we ran stock PHP 8.4.29 NTS and two reusable builds from the same [release compiler](https://github.com/nWidart/phpc/commit/1050aba3c342f3144734432a211329f1cd3b69cb) at `1050aba` on an Apple M3 Max, 16 logical CPUs, 128 GiB, macOS 27.2.1 arm64. Composer 2.10.3 installed the locked dependencies. Python 3.15.3 drove 30 serial rounds. One-minute load fell from 12.90 to 10.34.

**Status:** Historical. See [the follow-up comparison](loops.md) for the compiler that keeps unseen loops. These are local CLI workloads. The shipping case tests a deliberately incomplete training set. It cannot predict how often real applications miss a profitable wrapper.

## Selection and coverage

Training called `Shipping\domestic` once and never called `Shipping\express`.
The default build emitted both wrappers. The profiled build kept the observed
domestic wrapper and left express in PHP. On the held-out comparison, domestic
still dispatched natively and express still ran once. Losing that second
native loop coincided with a median paired penalty of 3.85 µs.

Counts below are from one untimed evaluation per mode. Stock calls include
all observed PHP functions, methods and closures, including autoloading,
vendor code and the driver. Internal functions and script frames are excluded.
The last two columns count successful native dispatches. No timed input
triggered fallback or replay in preflight.

| Case | Stock calls | Wrappers, default → profiled | Default native | Profiled native |
|---|---:|---:|---:|---:|
| Monolog | 207 | 0 → 0 | 0 | 0 |
| PHP-Parser | 698 | 0 → 0 | 0 | 0 |
| PSR-7 download | 282 | 0 → 0 | 0 | 0 |
| Request targets | 273 | 1 → 0 | 3 | 0 |
| Domestic | 250 | 2 → 1 | 1 | 1 |
| Compare | 251 | 2 → 1 | 2 | 1 |

All controls were available. The first three had no candidates on this
revision. Eligibility can change with compiler support for functions such as
`strlen`. The request-target fixture exercises a separate
[profiler limitation](https://nwidart.github.io/phpc/guides/profile-guided/#read-the-decisions).
Its arrow function ran during training but the collector could not attribute
it. The profile reported zero calls. Only the named shipping functions
demonstrate selection based on which paths ran.

## Latency

Each cell gives p50 / nearest-rank p95 / maximum over 30 samples. A win
means the profiled build took less time than default in the same round.
All 1,080 timed processes succeeded with matching outputs and no diagnostics.

| Cold (ms) | Stock PHP | Default | Profiled | Profiled wins vs default |
|---|---:|---:|---:|---:|
| monolog | 56.24 / 58.25 / 63.92 | 57.92 / 60.90 / 79.91 | 57.71 / 63.86 / 78.78 | 18/30 |
| php-parser | 59.65 / 62.61 / 71.29 | 62.03 / 73.84 / 95.55 | 61.65 / 69.37 / 83.62 | 16/30 |
| psr7 | 55.90 / 60.20 / 62.56 | 58.25 / 62.05 / 65.02 | 58.88 / 62.43 / 77.38 | 15/30 |
| targets | 56.31 / 58.92 / 63.32 | 57.76 / 60.01 / 62.70 | 57.79 / 59.80 / 63.61 | 14/30 |
| domestic | 56.65 / 60.43 / 63.56 | 57.58 / 62.10 / 69.54 | 58.47 / 60.63 / 64.61 | 11/30 |
| compare | 57.03 / 59.03 / 59.68 | 58.14 / 61.08 / 61.30 | 58.03 / 60.04 / 62.33 | 16/30 |

| Warm (µs) | Stock PHP | Default | Profiled | Profiled wins vs default |
|---|---:|---:|---:|---:|
| monolog | 10.01 / 11.18 / 11.20 | 9.93 / 11.00 / 12.80 | 9.97 / 12.38 / 13.15 | 14/30 |
| php-parser | 114.91 / 120.54 / 134.71 | 115.09 / 124.34 / 129.40 | 114.65 / 124.92 / 127.68 | 14/30 |
| psr7 | 14.17 / 16.07 / 17.52 | 14.27 / 16.45 / 17.56 | 14.04 / 15.67 / 17.01 | 18/30 |
| targets | 16.60 / 17.45 / 18.28 | 16.91 / 18.72 / 19.53 | 16.97 / 18.13 / 25.77 | 16/30 |
| domestic | 46.20 / 49.43 / 50.09 | 41.61 / 46.32 / 168.02 | 41.43 / 44.37 / 45.91 | 19/30 |
| compare | 51.09 / 57.67 / 58.15 | 42.15 / 46.15 / 49.35 | 46.52 / 49.99 / 61.96 | 0/30 |

Stock had the lowest median cold time in every case. The largest cold
increase against default was 0.89 ms for domestic. The largest warm
regression was the comparison route, where p95 also grew from 46.15 to
49.99 µs. Both builds beat stock on warm shipping. The default compiler
already provided that advantage.

The host was shared. Desktop and browser activity overlapped measurement,
with compiler and virtual machine activity also observed around the run.
One-minute load ranged from 10.11 to 13.30 across round starts. Round 11
contained the worst cold PHP-Parser sample for all three modes. In round 24
the default domestic batch took 16.80 ms, or 168.02 µs per request on average.
The data cannot identify a cause for these stalls. We kept every sample.
The controls with identical wrapper plans moved by up to 1.66% at the warm
median. Small shifts, including the 0.41% domestic decrease, are inconclusive.

## What ran

The [driver](run.py) stages five disposable Composer projects. Each uses the
[same lockfile](../coverage/apps/composer.lock) with Monolog 3.14.0, PHP-Parser
5.10.0 and Guzzle PSR-7 3.7.0. All nine packages stay in Zend. No network,
database or framework runs in the measured processes.

The four [existing programs](../coverage/apps/README.md) have fixed inputs
and check their own results. The driver copies their declarations unchanged
up to the top-level exercise, then supplies a callable version of that exercise
so inputs can vary and validation can happen outside the timer. The originals
run separately as stock checks. Treat these timings as specific to these
adapters.

| Program | Training input | Timed input |
|---|---|---|
| [Monolog](run-monolog.php) | 11 order rows | 42 order rows, plus the same returns log |
| [PHP-Parser](run-php-parser.php) | Controller with editAction | Original controller with showAction |
| [PSR-7 download](run-psr7.php) | Range from byte 3 | Range from byte 7, with private path denied |
| [Request targets](run-targets.php) | GET /training | OPTIONS, CONNECT and GET /orders |
| [Shipping](run-shipping.php) | Domestic quote for weights 2, 5 and 7 | Domestic quote or comparison for 1,024 weights, 1 through 256 four times |

Shipping is a synthetic PSR-7 batch quote. Each invocation parses an HTTP
request, decodes a JSON array, prices the parcels and serializes the HTTP
response. Composer loads [two named functions](rates.php) via its files
autoload list. Each sums weight times a constant rate. Both routes return
394,752 cents for domestic. The comparison also returns 921,088 cents for
express. Both use the same trained artifact. This tests a concentrated
amount of integer work and an omitted route, with no production traffic mix.

## Timing and validation

All projects finish preflight before round one. The driver checks installed
package versions and distribution references, compares training output with
plain PHP, and reconciles the profiled decisions with both builds' numbered
helpers. The [coverage observer](../coverage/observer.c) compares PHP calls
by file, line and name. The driver reconciles those calls with dispatch
traces, repeats tracing without the observer and checks the full batch trace
including warmup. A separate untimed domestic request with a single maximum
64-bit integer triggered one fallback per build and matched stock PHP's caught
return TypeError and message. This probe contributes no timing samples.

Each round visits the six cases in table order. Within a case each mode runs
a fresh one-shot process followed by a separate warm batch process. All six
mode permutations occur five times. Each process runs serially with
`php -n -d display_errors=stderr`, adding only its own `native.so` for builds.
No OPcache, JIT, Xdebug, cost model, observer or tracing during measurement.

- Cold measures Python wall time from launching PHP through stdout and
  stderr capture and process exit. It includes startup, autoloading, one
  operation and shutdown. Filesystem caches were already warm.
- Warm uses [hrtime](main.php) around 100 operations after ten untimed
  warmups. It includes the loop and retaining each result. Startup,
  autoload bootstrap, input generation, batch encoding and validation are
  outside the timer. Warm tails describe batch averages. An individual
  request can stall longer.
- Every process must exit successfully with empty stderr. The parent compares
  each warmup, each timed response and the one-shot stdout against the stock
  oracle, including the private status and complete serialized PSR-7 response.
  It rejects nonpositive times and aborts on a mismatch. The [raw JSON](samples.json)
  includes SHA-256 digests, decisions, dispatch counts, UTC timestamps, load
  averages and all samples. Each pair is cold nanoseconds and warm batch
  nanoseconds in that round's mode order.

## Reproduce

Use the [normal toolchain](../../CONTRIBUTING.md#set-up), 64-bit PHP, Python
3.9+ and the fixtures from this report. Build the measured compiler from its
own revision if the checkout has moved on. Run from the repository root.

~~~sh
base=$(mktemp -d)
git cat-file -e 1050aba3c342f3144734432a211329f1cd3b69cb^{commit} 2>/dev/null || git fetch origin refs/pull/60/head
git archive 1050aba3c342f3144734432a211329f1cd3b69cb | tar -xf - -C "$base"
(cd "$base" && cargo build --release --locked --jobs 1)
composer install --working-dir=benchmarks/coverage/apps \
  --prefer-dist --no-dev --no-plugins --no-scripts --no-interaction
python3 -B benchmarks/composer-profile/test_run.py
python3 -B benchmarks/composer-profile/run.py --legacy --phpc "$base/target/release/phpc" \
  --rounds 30 --count 100 > "$base/run.json"
python3 -B benchmarks/composer-profile/summarize.py "$base/run.json"
~~~

The driver uses `phpc profile --composer ENTRY calls.json -- INPUT`, then
`phpc build --composer ENTRY DEFAULT` and
`phpc build --composer --profile calls.json ENTRY PROFILED`. To regenerate
the published tables alone, pass `benchmarks/composer-profile/samples.json`
to [summarize.py](summarize.py).

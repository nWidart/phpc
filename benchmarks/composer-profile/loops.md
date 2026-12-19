# Keeping loops missed by training

**Result:** On warm two-rate shipping quotes for 1,024 parcels, retaining the unseen express loop cut median time from 47.29 to 43.33 µs per request. The new profile won all 24 pairs against the previous profile. The default build took 43.49 µs. Keeping the loop recovered the default build's performance. Cold two-rate time rose from 57.82 to 59.35 ms on a busy host.

**Setup:** On 2026-12-18 we compared release compilers [e31106c](https://github.com/nWidart/phpc/commit/e31106c72c31e594242a9132527a89d367d8d4a9) and [37a71c7](https://github.com/nWidart/phpc/commit/37a71c7f9256c21312a6709306f0463571a4e9e0) with PHP 8.4.29 NTS, Composer 2.10.3 and Python 3.15.3 on macOS 27.2.1 arm64, Apple M3 Max, 16 logical CPUs and 128 GiB of RAM. One-minute load ranged from 37.49 to 50.39 at round starts.

**Status:** Current for this synthetic PSR-7 workload. The measurement tests a specific risk of incomplete training. It gives no evidence that profiling beats the default build.

## What changed

The [earlier run](README.md) trained on a domestic quote for three parcels.
The profile recorded one call to `Shipping\domestic` and none to
`Shipping\express`. The previous compiler left the express calculation in
PHP. The new compiler keeps it because the body iterates over the input.
This applies to [other eligible loops](https://nwidart.github.io/phpc/guides/profile-guided/#read-the-decisions)
too. Call counts alone cannot predict how long the next loop will run.

The [driver](run.py) used the same staged Composer app and domestic training
request for both compilers. Each collected its own profile because profiles
include a compiler digest. The four modes were stock PHP, the new default
build without a profile, the new profiled build and the previous profiled
build. All three builds used reusable extensions. The driver verified that
the two compilers agreed on the default set of candidates.

[Shipping](run-shipping.php) parses a PSR-7 request, decodes JSON, computes
one or two [rates](rates.php) and serializes the HTTP response. The domestic
control and two-rate comparison used 1,024 parcel weights, 1 through 256
repeated four times. The other two comparisons used an empty array and
weights 2, 5 and 7. The [lockfile](../coverage/apps/composer.lock) pins
Guzzle PSR-7 3.7.0. There is no network or database access during a quote.

Before timing, the driver checked the complete stock response against
independent totals and matched PHP calls with a Zend observer. Traces with
and without the observer and for whole batches confirmed one native call
for domestic in each build. On every two-rate input the new profiled and
default builds also executed express natively. The previous profile left
express in PHP. A separate domestic overflow probe required native fallback
and the stock TypeError message for each build.

## Timing

Each round ran the four cases serially. All 24 permutations of the four
modes ran once per case. Each mode launched a one-shot PHP process and a
separate batch process with `php -n -d display_errors=stderr`, loading only
the build's extension when applicable. OPcache, JIT, the optional cost
model, tracing and the observer were off.

- Cold time covers launch through output capture and exit, with warm
  filesystem caches.
- Warm time covers 100 operations after ten warmups. The [PHP timer](main.php)
  includes the loop and retaining results, excluding startup, autoload
  bootstrap, batch encoding and validation. Warm tails are batch averages.
- Every process had to exit successfully with empty stderr. The harness
  checked every cold response, warmup and timed result against stock PHP.

Tables show p50 / nearest-rank p95 / maximum. Wins compare the new profile
with the previous profile within the same round. The [raw data](loops.json)
includes mode order, timings, host load, decisions, dispatch counts and
digests. All samples were retained.

| Cold (ms) | Stock PHP | Default | Profiled | Previous | Profiled wins vs previous |
|---|---:|---:|---:|---:|---:|
| domestic | 56.81 / 78.81 / 114.41 | 57.89 / 73.67 / 93.40 | 57.60 / 65.93 / 105.10 | 59.28 / 70.79 / 73.25 | 19/24 |
| compare | 56.04 / 72.52 / 89.66 | 59.45 / 73.00 / 123.61 | 59.35 / 110.26 / 141.58 | 57.82 / 93.92 / 179.17 | 8/24 |
| empty | 58.38 / 78.64 / 103.66 | 58.37 / 70.42 / 73.96 | 59.43 / 91.94 / 125.72 | 59.43 / 85.07 / 104.25 | 10/24 |
| short | 56.48 / 74.12 / 84.62 | 58.83 / 90.01 / 105.42 | 59.61 / 91.90 / 106.21 | 58.97 / 83.72 / 86.72 | 10/24 |

| Warm (µs) | Stock PHP | Default | Profiled | Previous | Profiled wins vs previous |
|---|---:|---:|---:|---:|---:|
| domestic | 46.56 / 55.63 / 61.49 | 41.50 / 43.58 / 50.04 | 42.15 / 45.00 / 46.66 | 41.81 / 43.78 / 51.19 | 7/24 |
| compare | 52.18 / 58.75 / 60.83 | 43.49 / 45.68 / 65.45 | 43.33 / 45.63 / 45.71 | 47.29 / 53.18 / 77.68 | 24/24 |
| empty | 13.25 / 14.97 / 16.71 | 13.27 / 14.41 / 14.52 | 13.35 / 14.28 / 15.63 | 13.29 / 14.37 / 14.67 | 12/24 |
| short | 13.52 / 17.25 / 17.76 | 13.49 / 14.48 / 15.14 | 13.42 / 15.14 / 19.79 | 13.56 / 15.66 / 53.86 | 19/24 |

All 768 timed processes passed. Warm comparison latency fell 8.4% by the
ratio of medians. The median paired saving was 4.14 µs. The new profile's
p95 fell from 53.18 to 45.63 µs. On the domestic control warm time rose
0.8%. Empty and three-parcel warm medians changed by about 1% or less.
We treat those shifts and the 0.37% difference from default on the large
comparison as inconclusive.

Cold comparisons favored the previous profile in 16 of 24 pairs. The new
profile's p95 rose from 93.92 to 110.26 ms, while its maximum fell from
179.17 to 141.58 ms. Virtual machine and desktop activity were visible on
the shared host around the run. The data cannot attribute these stalls
to compiler choices. Stock PHP had the lowest median cold time in every
case. Measure the application's own mix of short and long requests before
choosing a profile.

## Reproduce

Use the [normal toolchain](../../CONTRIBUTING.md#set-up) with 64-bit PHP
and Python 3.9 or later. Run from a checkout containing the measured commits.
The earlier revision has the same compiler sources as the original study.

~~~sh
base=$(mktemp -d)
for revision in e31106c 37a71c7; do
  mkdir "$base/$revision"
  git archive "$revision" | tar -xf - -C "$base/$revision"
  (cd "$base/$revision" && cargo build --locked --release --jobs 3)
done
cd "$base/37a71c7"
composer install --working-dir=benchmarks/coverage/apps \
  --prefer-dist --no-dev --no-plugins --no-scripts --no-interaction
python3 -B benchmarks/composer-profile/test_run.py
python3 -B benchmarks/composer-profile/run.py \
  --previous "$base/e31106c/target/release/phpc" --rounds 24 --count 100 > "$base/run.json"
python3 -B benchmarks/composer-profile/summarize.py "$base/run.json"
~~~

To regenerate the tables alone, run the last command with
`benchmarks/composer-profile/loops.json` from the repository root.

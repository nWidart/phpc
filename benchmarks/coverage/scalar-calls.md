# Scalar wrapper costs

**Result:** Leaving the request-target calculation in PHP cut its median from 31.84 to 14.60 ns per call on PHP 8.4.29. Stock PHP took 14.27 ns. All nine cases that lost their wrappers improved in at least 28 of 30 pairs on each PHP version. Keeping the 64-iteration loop native cost 74.42 ns against 73.84 ns previously and 891.74 ns in stock PHP.

**Setup:** On 2026-12-18 we compared release compilers `59b242e` and `372ade6` on a 16-core Apple M3 Max running macOS 27.2.1 arm64. Both used `PHPC_COST_MODEL=1` at build time with no training profile. Each run used the same PHP CLI and matching headers for stock and both reusable builds. We used PHP 8.4.29 and 8.3.38 NTS with `php -n`, without a framework, OPcache or JIT.

**Status:** Current. This measures warm direct calls. Compilation, process startup, application I/O and request latency are outside the timer.

## What changes

The [earlier experiment](free-calls.md) measured the cost of wrapping a multiply and add. This [fixture](scalar_calls.php) includes the length calculations from [partial downloads](apps/psr7.php) and [request targets](apps/targets.php), plus arithmetic, byte reads and four controls. Zend calls the PHP function in either build. A wrapper adds a call into C and checks the result before returning or replaying the PHP body.

The new [opt-in rule](https://nwidart.github.io/phpc/explanation/function-discovery/#scalar-entry-costs) skips a direct entry with up to four simple operations. Two byte reads and one addition fit. Three reads and two additions stay native and beat stock PHP on both versions. A four-operation arithmetic expression also benefits from staying in PHP. This is a heuristic for these costs, with no universal crossover at five operations.

The three-byte sum, integer division, two inlined calls and loop kept their native entries. On PHP 8.4, division rose from 16.62 to 17.47 ns and the slowest batch of inlined pairs rose from 51.77 to 139.34 ns per call. Division was slower than stock on both versions. We left division outside the rule because the fixture covers only a positive dividend and a constant divisor. On PHP 8.3 the two-byte median improved but its p95 rose from 30.55 to 43.92 ns. The host was busy. Small differences and movements in unchanged controls need replication.

## Reading the tables

Each cell gives p50 / nearest-rank p95 / maximum in ns per outer call over 30 batch averages. A win means the new build took less time than the previous build in the same round. The maximum captures slow batches and cannot identify individual stalls. Compare implementations within each run.

## PHP 8.4.29

One-minute host load went from 12.04 to 12.12. [Raw samples](scalar-84.json)

| Call | Stock PHP | Previous | New | Wins vs previous |
|---|---:|---:|---:|---:|
| Remaining bytes | 11.95 / 21.83 / 26.00 | 28.89 / 44.55 / 60.59 | 12.03 / 19.17 / 21.94 | 30/30 |
| Length | 9.69 / 18.78 / 18.86 | 25.90 / 42.62 / 57.23 | 10.00 / 15.82 / 16.27 | 30/30 |
| Remaining request budget | 14.27 / 28.64 / 32.40 | 31.84 / 56.74 / 57.88 | 14.60 / 22.65 / 27.72 | 30/30 |
| Instance multiply | 11.56 / 26.93 / 47.54 | 18.03 / 33.56 / 41.16 | 11.74 / 19.10 / 21.50 | 30/30 |
| Static multiply and add | 10.93 / 18.43 / 36.16 | 17.86 / 30.24 / 37.52 | 11.18 / 23.25 / 27.50 | 29/30 |
| One byte | 16.10 / 24.92 / 67.04 | 28.30 / 43.01 / 48.22 | 15.40 / 28.86 / 33.18 | 30/30 |
| Two bytes | 21.99 / 44.70 / 73.60 | 27.69 / 44.86 / 46.26 | 22.68 / 40.01 / 41.63 | 29/30 |
| Three bytes | 29.47 / 52.53 / 56.89 | 26.69 / 44.49 / 51.34 | 25.38 / 40.32 / 54.84 | 26/30 |
| Integer division | 15.18 / 23.55 / 35.80 | 16.62 / 29.11 / 33.82 | 17.47 / 27.65 / 38.06 | 7/30 |
| Masked value | 10.65 / 18.77 / 42.13 | 16.86 / 26.30 / 27.62 | 10.66 / 21.80 / 24.05 | 29/30 |
| Masked value plus fee | 11.55 / 18.89 / 18.90 | 16.34 / 26.59 / 26.80 | 11.69 / 22.40 / 26.05 | 30/30 |
| Two inlined calls | 33.66 / 54.49 / 114.88 | 26.87 / 45.47 / 51.77 | 24.81 / 46.65 / 139.34 | 27/30 |
| 64-iteration loop | 891.74 / 1581.96 / 1938.62 | 73.84 / 122.26 / 126.94 | 74.42 / 124.74 / 185.81 | 12/30 |

## PHP 8.3.38

One-minute host load went from 12.12 to 11.85. [Raw samples](scalar-83.json)

| Call | Stock PHP | Previous | New | Wins vs previous |
|---|---:|---:|---:|---:|
| Remaining bytes | 12.16 / 13.73 / 14.32 | 29.13 / 31.72 / 33.39 | 12.03 / 13.36 / 14.19 | 30/30 |
| Length | 10.07 / 11.18 / 12.11 | 26.80 / 29.56 / 30.10 | 10.01 / 11.13 / 11.44 | 30/30 |
| Remaining request budget | 14.69 / 16.84 / 17.14 | 33.06 / 36.26 / 37.52 | 14.45 / 16.27 / 16.82 | 30/30 |
| Instance multiply | 11.81 / 12.96 / 13.53 | 18.33 / 21.12 / 21.29 | 11.72 / 13.33 / 13.73 | 30/30 |
| Static multiply and add | 11.21 / 12.49 / 12.74 | 17.37 / 20.45 / 20.59 | 11.19 / 12.39 / 13.27 | 30/30 |
| One byte | 16.09 / 17.62 / 18.08 | 28.18 / 30.93 / 34.21 | 16.22 / 17.36 / 18.10 | 30/30 |
| Two bytes | 23.13 / 25.81 / 27.14 | 28.13 / 30.55 / 33.94 | 23.02 / 43.92 / 46.55 | 28/30 |
| Three bytes | 30.36 / 33.78 / 34.52 | 28.25 / 31.08 / 31.19 | 27.08 / 30.16 / 32.27 | 21/30 |
| Integer division | 15.17 / 17.48 / 17.58 | 17.36 / 19.44 / 20.29 | 17.13 / 18.32 / 20.39 | 17/30 |
| Masked value | 11.38 / 13.19 / 13.60 | 17.35 / 19.11 / 19.20 | 11.46 / 12.92 / 14.18 | 30/30 |
| Masked value plus fee | 12.51 / 13.63 / 14.40 | 17.34 / 18.92 / 20.15 | 12.59 / 13.62 / 14.17 | 30/30 |
| Two inlined calls | 33.21 / 37.72 / 38.55 | 27.24 / 29.30 / 29.99 | 26.14 / 27.93 / 31.21 | 24/30 |
| 64-iteration loop | 937.40 / 986.89 / 1035.25 | 78.49 / 83.93 / 88.10 | 76.72 / 86.42 / 101.44 | 18/30 |

## Application checks

The [Composer matrix](apps/README.md) counted 1,471 stock user calls across Monolog 3.14.0, PHP-Parser 5.10.0 and two Guzzle PSR-7 3.7.0 workloads under PHP 8.4.29. Both default builds dispatched nine native calls. With the opt-in rule, six became two. One `remainingBytes` call and three `RequestLimits::remaining` calls moved to PHP. Both `importedRows` calls kept their guarded array reads. The candidate's reusable and relocated embedded applications matched stock output and dispatch expectations. These counts give no estimate of application speedup.

## Reproduce

Run from the candidate revision with PHP and matching `php-config` on PATH. Repeat the last command with the other PHP version in a separate output file.

~~~sh
base=$(mktemp -d)
git archive 59b242e | tar -xf - -C "$base"
(cd "$base" && cargo build --release --locked)
cargo build --release --locked
python3 -B benchmarks/coverage/method_calls.py --scalar \
  --reference "$base/target/release/phpc" --phpc target/release/phpc \
  --rounds 30 --calls 50000 > "$base/scalar-$(php -n -r 'echo PHP_VERSION;').json"
~~~

The [runner](method_calls.py) clears inherited `PHPC_*` settings. It checks the selected declarations and exact native traces before timing, with 13 native calls previously and four now. All six process orders run five times. Each process warms each case with 1,024 untimed calls and then measures 50,000 calls with `hrtime`, including the caller loop and checksum addition. Case order is fixed. Each timed launch must exit successfully with empty stderr, correct ordered checksums and positive elapsed times. All 180 timed launches passed.

The linked JSON files store the original sample arrays in round order, hashes and host load. The runner also calculates distributions and paired differences. To repeat the separate coverage checks, follow the [matrix setup](apps/README.md#run-the-matrix), use `--phpc "$base/target/release/phpc"` for the previous compiler and `--embedded` with the matching SDK for the candidate.

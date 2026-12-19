# Module selection, startup and peak memory

**Result:** Under the same executable size cap, static dependency ranking cut median Laravel JSON launch time from 46.30 to 43.17 ms. Median peak RSS rose from 45.55 to 47.77 MiB. The JSON-trained executable launched in 41.57 ms with 49.26 MiB peak RSS. The repeat confirmed the tradeoff on JSON and held-out Blade. Symfony Console saw smaller gains. Monolog and Guzzle PSR-7 showed no reliable reason to spend more space.

**Setup:** Two runs on 2026-12-19, 20 balanced rounds each, driver `06abe11`, release compiler `bca4c77`, 16-core Apple M3 Max, macOS 27.2.1 arm64, GCC HYBRID web SDK with PHP 8.4.29 NTS. Each launch performed one operation in a fresh CLI process with empty application state. One-minute load ranged from 48.23 to 52.91 in run A and 33.78 to 38.65 in run B. Both were busy. Compare within each run.

**Status:** Current. All 1,000 timed launches and 50 preflights passed. No Linux, cold filesystem, persistent worker or HTTP transport measurements here. See the [HTTP experiment](../web/module-budget.md) for a separate, earlier web workload.

## What to choose

- For Laravel, prefer static ranking when training is unavailable and another 2.2 MiB of peak RSS is acceptable relative to size-only selection. Static won 38 of 40 paired launches on each route across the two runs. Avoiding decompression for more frequently used modules helps even when the binary stores fewer modules raw.
- A representative trace saved more time on both routes. Training saw only JSON, while Blade also loads a compiled view. Both routes use the same controller. This does not establish transfer across unrelated routes.
- If memory or disk space matters more, keep compression. On JSON, the compressed build used roughly 4 MiB less peak RSS than the trained one. Equal file size limits do not imply equal memory footprints.
- On Symfony Console the trained build won 17 of 20 pairs in both runs. Static had a smaller lead. On Monolog the static paired difference changed sign. On PSR-7, static trailed plain compression slightly in the repeat and its first-run p95 exceeded the size-only control by 4.75 ms. Avoid conclusions from small gaps on this host.

## Fresh process time

Cells show median / nearest-rank p95 / maximum in **milliseconds**. Savings are medians of `1 − candidate / size-only` for matched rounds, with faster rounds in parentheses. A negative value means slower. These differ from ratios of column medians.

| Application | Variant | Run A | Run B | Saving A | Saving B |
|---|---|---:|---:|---:|---:|
| Laravel JSON | SDK PHP | 82.98 / 105.16 / 107.75 | 75.95 / 80.69 / 81.11 | — | — |
| Laravel JSON | Compressed | 47.36 / 56.77 / 57.06 | 43.03 / 45.83 / 49.99 | — | — |
| Laravel JSON | Size only | 46.30 / 53.02 / 53.55 | 43.06 / 48.22 / 48.42 | — | — |
| Laravel JSON | Static | 43.17 / 52.28 / 56.58 | 39.88 / 42.44 / 43.85 | +5.3% (18/20) | +6.9% (20/20) |
| Laravel JSON | Trained | 41.57 / 46.51 / 58.97 | 36.67 / 37.85 / 39.39 | +11.9% (18/20) | +14.4% (20/20) |
| Laravel Blade | SDK PHP | 90.85 / 105.29 / 116.72 | 78.71 / 81.18 / 82.92 | — | — |
| Laravel Blade | Compressed | 48.47 / 55.80 / 69.54 | 43.11 / 44.82 / 45.21 | — | — |
| Laravel Blade | Size only | 48.24 / 53.59 / 54.89 | 42.65 / 45.40 / 47.13 | — | — |
| Laravel Blade | Static | 46.10 / 51.27 / 51.51 | 40.47 / 43.52 / 43.62 | +4.4% (19/20) | +6.0% (19/20) |
| Laravel Blade | Trained | 42.16 / 46.29 / 53.54 | 37.03 / 38.69 / 44.45 | +12.8% (19/20) | +13.8% (20/20) |
| Symfony Console | SDK PHP | 33.11 / 41.64 / 42.35 | 30.62 / 32.42 / 35.62 | — | — |
| Symfony Console | Compressed | 21.57 / 31.59 / 39.05 | 19.68 / 21.59 / 22.22 | — | — |
| Symfony Console | Size only | 21.07 / 27.32 / 34.01 | 19.22 / 21.20 / 21.33 | — | — |
| Symfony Console | Static | 20.87 / 25.71 / 25.88 | 19.08 / 21.06 / 21.14 | +2.9% (14/20) | +1.4% (13/20) |
| Symfony Console | Trained | 20.62 / 24.19 / 26.07 | 18.36 / 20.69 / 22.02 | +3.9% (17/20) | +3.8% (17/20) |
| Monolog | SDK PHP | 21.45 / 27.58 / 29.72 | 19.34 / 21.62 / 22.21 | — | — |
| Monolog | Compressed | 17.54 / 20.79 / 21.00 | 15.49 / 17.12 / 17.13 | — | — |
| Monolog | Size only | 17.13 / 26.35 / 27.05 | 15.48 / 17.06 / 19.91 | — | — |
| Monolog | Static | 17.13 / 24.21 / 27.76 | 15.23 / 16.56 / 18.30 | -1.1% (9/20) | +0.8% (11/20) |
| Monolog | Trained | 16.84 / 22.97 / 23.69 | 15.16 / 17.47 / 25.62 | 0.0% (10/20) | -0.5% (9/20) |
| Guzzle PSR-7 | SDK PHP | 23.32 / 27.25 / 27.53 | 19.81 / 21.73 / 22.17 | — | — |
| Guzzle PSR-7 | Compressed | 18.64 / 24.97 / 33.97 | 15.45 / 18.87 / 24.66 | — | — |
| Guzzle PSR-7 | Size only | 18.44 / 20.96 / 25.24 | 16.02 / 19.85 / 20.03 | — | — |
| Guzzle PSR-7 | Static | 18.36 / 25.71 / 28.85 | 15.48 / 16.61 / 17.06 | +1.2% (12/20) | +5.2% (13/20) |
| Guzzle PSR-7 | Trained | 17.93 / 23.75 / 33.24 | 15.48 / 17.82 / 20.21 | +1.6% (12/20) | +2.8% (15/20) |

## Peak resident memory

Each cell shows median / p95 / maximum in **MiB** across individual process peaks. The [measurement helper](process_rss.py) reads the launched child's `ru_maxrss` from `wait4`. macOS reports bytes. The Linux conversion from KiB has a unit test but was not measured here. RSS includes resident executable and library pages. It cannot identify unique private heap usage or predict aggregate memory across workers.

| Application | Variant | Run A | Run B |
|---|---|---:|---:|
| Laravel JSON | SDK PHP | 37.33 / 37.45 / 37.47 | 37.30 / 37.38 / 37.41 |
| Laravel JSON | Compressed | 45.37 / 45.47 / 45.52 | 45.23 / 45.45 / 45.47 |
| Laravel JSON | Size only | 45.55 / 45.64 / 45.67 | 45.50 / 45.62 / 45.62 |
| Laravel JSON | Static | 47.77 / 47.88 / 47.89 | 47.70 / 47.81 / 47.89 |
| Laravel JSON | Trained | 49.26 / 49.30 / 49.31 | 49.21 / 49.30 / 49.31 |
| Laravel Blade | SDK PHP | 37.49 / 37.55 / 37.58 | 37.44 / 37.55 / 37.56 |
| Laravel Blade | Compressed | 45.65 / 45.77 / 45.77 | 45.59 / 45.75 / 45.77 |
| Laravel Blade | Size only | 45.86 / 45.95 / 45.95 | 45.86 / 45.97 / 45.97 |
| Laravel Blade | Static | 48.08 / 48.17 / 48.20 | 48.05 / 48.14 / 48.16 |
| Laravel Blade | Trained | 49.45 / 49.53 / 49.55 | 49.34 / 49.48 / 49.55 |
| Symfony Console | SDK PHP | 21.40 / 21.48 / 21.53 | 21.35 / 21.44 / 21.44 |
| Symfony Console | Compressed | 22.35 / 22.42 / 22.42 | 22.26 / 22.34 / 22.34 |
| Symfony Console | Size only | 22.67 / 22.75 / 22.75 | 22.59 / 22.73 / 22.78 |
| Symfony Console | Static | 22.65 / 22.75 / 22.75 | 22.58 / 22.70 / 22.70 |
| Symfony Console | Trained | 22.93 / 23.02 / 23.09 | 22.86 / 22.97 / 22.98 |
| Monolog | SDK PHP | 18.44 / 18.53 / 18.53 | 18.38 / 18.50 / 18.53 |
| Monolog | Compressed | 18.71 / 18.84 / 18.84 | 18.67 / 18.77 / 18.80 |
| Monolog | Size only | 18.77 / 18.83 / 18.88 | 18.77 / 18.81 / 18.84 |
| Monolog | Static | 18.89 / 18.98 / 19.02 | 18.85 / 18.97 / 18.97 |
| Monolog | Trained | 18.80 / 18.84 / 18.88 | 18.77 / 18.88 / 18.89 |
| Guzzle PSR-7 | SDK PHP | 18.66 / 18.75 / 18.83 | 18.62 / 18.72 / 18.73 |
| Guzzle PSR-7 | Compressed | 18.95 / 19.00 / 19.02 | 18.89 / 18.98 / 19.02 |
| Guzzle PSR-7 | Size only | 18.98 / 19.11 / 19.11 | 18.95 / 19.08 / 19.09 |
| Guzzle PSR-7 | Static | 19.05 / 19.16 / 19.20 | 18.97 / 19.08 / 19.14 |
| Guzzle PSR-7 | Trained | 19.09 / 19.12 / 19.19 | 19.05 / 19.12 / 19.19 |

## Executable size and selection

All sizes are whole-file bytes. Each capped cell shows bytes and the number of compressed candidates stored raw. The two Laravel cases share a binary. Each app keeps its full module inventory.

| Application | Compressed | Cap | Size only | Static | Trained |
|---|---:|---:|---:|---:|---:|
| Laravel | 52,077,304 | 56,271,608 | 56,254,840 (1,397) | 56,271,352 (214) | 56,271,352 (375) |
| Symfony Console | 27,358,568 | 27,882,856 | 27,870,440 (126) | 27,870,440 (41) | 27,870,440 (76) |
| Monolog | 26,863,288 | 26,994,360 | 26,978,872 (32) | 26,978,872 (22) | 26,978,872 (20) |
| Guzzle PSR-7 | 26,879,720 | 27,010,792 | 26,995,304 (36) | 26,995,304 (16) | 26,995,304 (17) |

The [driver](module_startup.py) uses the SDK CLI with `-n` for the source reference. The other four variants use `standalone --embedded --composer` with the full SDK extension set. The default compresses modules. The other three add `--binary-budget` at 4 MiB above compressed for Laravel, 512 KiB for Symfony and 128 KiB for each library workload.

Size only gives every audited module one synthetic hit with `--raw-modules=TRACE`. This holds the compiler, alignment retries and candidate pool constant against [static inference](https://nwidart.github.io/phpc/guides/module-storage/#static-priorities-without-training), which omits the trace. Trained uses the VM trace from one compressed launch per app. Only seen modules compete. The driver validates candidate counts and actual file sizes. Both runs reused the same 16 relocated executables. I checked their hashes and signatures, and confirmed HYBRID dispatch in the SDK CLI and each static build.

## Workloads and checks

The [dispatch fixtures](dispatch-apps.md) use Laravel 13.46.0, Symfony Console and DependencyInjection 7.4.27, Monolog 3.14.0 and Guzzle PSR-7 3.7.0. Laravel handles and terminates one synthetic quote request. The source reference compiles Blade into fresh state while the embedded executable loads a prepared view. Symfony constructs a container and executes one command. Monolog processes an import and PSR-7 handles a range request. PHP source versus embedded results include those deployment differences.

Build-time inputs are removed before preflights. A separate stock tree remains for the source reference. Each case gets one untimed preflight per variant per run. Embedded traces must match byte for byte, including native calls and a representative vendor module. Preflights saw 488 VM loads for JSON, 516 for Blade, 137 for Symfony and 30 each for Monolog and PSR-7. The driver rejects runtime Blade compilation by the embedded app, wrong output, unexpected diagnostics, nonzero exits, timeouts and missing measurements.

Timing spans process launch through exit, including PHP startup, application work, output and shutdown. It excludes state directory creation, capture file setup, validation, tracing, training and builds. Each launch has an empty PATH and private writable state. No process reuse, extra warmups or OS cache flushes. A balanced order rotates the five variants, with each variant occupying each position four times and following every other variant four times within each case. Workloads rotate across rounds.

[Run A](module-startup-samples.json) and [run B](module-startup-repeat.json) preserve binary and fixture hashes, load, trace proofs, summaries and raw samples in execution order within each case. Each sample is a pair of elapsed nanoseconds and peak RSS bytes. The second run reuses the prepared files and calls `measure` with a fresh application key. Compilers and tests for this experiment finished before timing. Other work on the host continued.

## Reproduce

Follow the [web SDK instructions](../web/dispatch.md#reproduce) for the GCC HYBRID installation only. Use PHP 8.4.29 on PATH, a populated Composer cache and a fresh framework output directory. From the repository root run

~~~sh
set -eu
cargo build --release --locked
export COMPOSER_DISABLE_NETWORK=1
examples/frameworks/setup.sh "$PWD/target/apps"
composer install --working-dir=benchmarks/coverage/apps \
  --prefer-dist --no-dev --no-plugins --no-scripts --no-interaction
python3 -B -m unittest discover -s benchmarks/coverage
python3 -B benchmarks/coverage/module_startup.py target/release/phpc \
  target/apps target/sdk/hybrid/install --rounds 20 > target/startup.json
~~~

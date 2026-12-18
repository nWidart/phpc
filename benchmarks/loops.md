# Whole-loop results

**Result:** Compiling the whole loop cut the dispatch kernel from 20.44 ns to 0.546 ns per iteration in plain PHP, a 37.4× median speedup, and 13.9× with tracing JIT. Hand-inlined PHP with JIT was essentially tied with the native loop. In the order-size experiment stock PHP won for empty orders, native won from two lines up, and at 64 lines plain PHP took 16.6× the native time.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, release compiler at `8d1433d`.\
**Status:** Current.

A [later re-run](rerun-2026-12-18.md) repeated the headline measurements on this page at `b94f892`. In that run the dynamic control compiles both arrow functions and runs slower than stock PHP.

These timings use reusable builds. They exclude the Rust compiler, standalone extraction and VM bundle loader. The [earlier measurements](results.md) cover the original wrappers and standalone startup separately.

## Removing calls from the inner loop

The [dispatch experiment](dispatch/README.md) sums `3 * ($i & 255)` for 200,000 iterations per batch. With wrappers, every iteration calls two typed PHP functions and each calls an internal helper. Compiling `batch` moves the entire loop and both checked operations into C. Preflight observed one native dispatch per batch, with no calls to the individual helpers.

Median / p95 in nanoseconds per iteration, computed from 40 warm batch times per cell. All 600 samples passed. One-minute load averages ranged from 16.06 to 16.22 at the start and end of the runs.

| Mode | PHP functions | Wrappers | Direct helpers | Inline PHP | Whole loop |
|---|---:|---:|---:|---:|---:|
| Plain | 20.44 / 21.54 | 40.40 / 42.59 | 14.80 / 16.11 | 4.33 / 5.04 | 0.546 / 0.614 |
| OPcache | 18.14 / 19.18 | 38.71 / 42.65 | 13.63 / 14.39 | 3.18 / 3.61 | 0.559 / 0.650 |
| Tracing JIT | 7.60 / 9.32 | 14.86 / 16.74 | 7.46 / 8.23 | 0.560 / 0.857 | 0.547 / 0.642 |

Against the original PHP functions the median speedups were 37.4×, 32.4× and 13.9× respectively. Hand-inlined PHP with JIT was essentially tied with the native loop. The largest whole-loop batch took 0.136 ms. The direct-helper control omits overflow replay. JIT status establishes enablement only. These results apply to in-range inputs for this specific kernel.

## How small can the loop be?

[orders.py](orders.py) copies the declarations from the [order example](../examples/loops.php) and replaces its CLI code with a PHP driver behind a standalone semicolon. Each sample sums 20,000 calls to `orderTotal`. Its loop computes a quantity, calls the three-argument `lineTotal` and updates an accumulator. The native version inlines the callee. The outer driver and checksum addition stay in PHP in both cases.

~~~sh
for mode in plain opcache jit; do
    python3 benchmarks/orders.py --mode "$mode" > "/tmp/orders-$mode.json"
done
~~~

Each size has a separate traced preflight that checks one outer helper per order, even for empty orders. Python checks the expected total independently, including warmups. The [warm runner](methodology.md) uses three warmups and ten timed batches per process with reversed order in the second round. Divide the JSON batch times by `calls_per_sample` for the table below. All 840 measured samples passed. One-minute load averages at run boundaries ranged from 12.28 to 13.56.

Each cell shows stock → native p50 in ns per order, with p95 in parentheses. Times include the common PHP driver.

| Lines | Plain | OPcache | Tracing JIT |
|---:|---:|---:|---:|
| 0 | 16.47 → 23.62 (18.65 → 24.86) | 14.49 → 20.52 (16.58 → 22.04) | 4.93 → 8.57 (7.19 → 11.28) |
| 1 | 39.78 → 24.24 (43.32 → 25.30) | 31.01 → 22.13 (34.17 → 24.35) | 9.65 → 8.63 (11.86 → 11.99) |
| 2 | 55.87 → 26.03 (58.54 → 28.54) | 43.49 → 22.29 (48.01 → 23.60) | 13.81 → 9.17 (16.41 → 11.54) |
| 4 | 101.94 → 27.73 (107.83 → 31.20) | 70.43 → 24.49 (77.06 → 24.83) | 22.29 → 9.20 (25.12 → 11.73) |
| 8 | 176.23 → 31.55 (186.66 → 34.13) | 137.54 → 26.64 (142.95 → 28.17) | 39.25 → 10.74 (46.87 → 13.42) |
| 16 | 327.60 → 35.97 (384.76 → 37.57) | 256.08 → 30.90 (270.44 → 32.54) | 74.09 → 16.16 (81.31 → 18.80) |
| 64 | 1232.40 → 74.43 (1439.27 → 83.75) | 928.62 → 69.35 (963.50 → 74.63) | 270.39 → 58.20 (302.38 → 66.93) |

Stock PHP won for empty orders. The native median was lower at one line, although the native JIT p95 was slightly higher and the slowest native one-line JIT sample averaged 18.62 ns per order. By two lines, both p50 and p95 favored native in all modes. At 64 lines the plain PHP median was 16.6× the native time and the JIT median was 4.6×. The crossover depends on the work inside the loop and the PHP runtime.

## Startup and dynamic control

The [default runner](methodology.md) completed 30 rows with 20 samples each and zero failures. One-minute load went from 13.47 to 16.07. Times in milliseconds show p50 / p95. The fresh CLI case runs one iteration, and a warm batch runs 50,000. With this sample size p99 equals the maximum.

| Mode | CLI stock | CLI whole loop | Warm stock | Warm wrappers | Warm whole loop |
|---|---:|---:|---:|---:|---:|
| Plain | 60.06 / 63.85 | 61.53 / 66.54 | 1.100 / 1.227 | 2.071 / 2.230 | 0.0283 / 0.0285 |
| OPcache | 58.22 / 64.34 | 60.60 / 65.72 | 0.917 / 0.986 | 1.968 / 2.084 | 0.0270 / 0.0305 |
| Tracing JIT | 60.03 / 65.60 | 61.56 / 66.99 | 0.366 / 0.450 | 0.762 / 0.844 | 0.0320 / 0.0352 |

Starting PHP and loading the extension dominates one-iteration runs. The whole-loop build took 226 ms once and produced 51,712 runtime bytes plus generated C. A source `phpc run` would build again on each invocation.

The dynamic array and closure fixture ran entirely in Zend. Its warm stock and build p50s were 1.825 and 1.785 ms plain, 1.833 and 2.012 ms under OPcache, and 0.613 and 0.610 ms with JIT. The OPcache control had a long tail, with build p95 of 6.85 ms and maximum of 8.78 ms despite identical PHP code. The longest cold sample was a 76.34 ms stock dynamic launch. Repeat before interpreting small differences.

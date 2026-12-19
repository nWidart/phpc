# Cost of checking linked PHP functions

**Result:** With eight linked helpers and one array item, precomputed keys reduced the median call from 141.38 to 101.66 ns. With one helper the median fell but p95 rose.

**Setup:** macOS on Apple arm64, PHP 8.4.29, 20 paired rounds of 200,000 calls. The reference recipe uses `c2c7db6`. The original run date and exact candidate revision were not recorded.

**Status:** Historical. These figures describe the original experiment. The recovered code has only been checked for correctness.

[bindings.py](bindings.py) generates a nine-file PHP program and packs it into a relocatable VM bundle. Each outer function sums the low byte of every integer in an array. The control writes the mask directly. Other variants forward the value through one, two, four or eight linked functions ending in the same mask. The compiler inlines the entire chain. Each linked definition must still be checked in the live Zend function table once per outer call, independent of the number of array elements.

~~~sh
cargo build --locked --release
python3 -B benchmarks/bindings.py --calls 200000 > /tmp/guards.json
~~~

For a matched comparison, build the previous compiler in a temporary directory. Both executables must support the same analysis report.

~~~sh
base=$(mktemp -d)
git archive c2c7db6 | tar -xf - -C "$base"
(cd "$base" && cargo build --locked --release)
python3 -B benchmarks/bindings.py --reference "$base/target/release/phpc" \
  --rounds 20 --calls 200000 > /tmp/paired-guards.json
~~~

## What the timer covers

The driver checks the stock PHP checksum first. For each compiler it verifies the exact dependency list, depth, matching arithmetic proofs, zero overflow checks and one outer native trace per test call. Timed runs disable tracing. Any incorrect result, unexpected diagnostic, missing sample or failed process stops the run.

Each round uses a new process per compiler. PHP warms up each case for 2,000 calls before timing the loop with `hrtime`. Compiler order alternates and depth order rotates and reverses. Each sample includes dynamic PHP invocation, the public wrapper, dispatch, loop and checksum. It excludes process startup and bundle verification. The JSON includes raw samples, SHA-256 compiler hashes, load, nearest-rank p95 and maxima. The percentiles describe **round averages**, so individual slow calls can be hidden.

Subtracting the depth-zero sample in the same process estimates the additional cost of the live checks. Code layout and cache effects can contribute to that difference. This experiment targets successful bindings with a common namespace and 33-byte names. It does not measure replay, application request throughput or startup.

## Local result

macOS on Apple arm64, PHP 8.4.29, 20 paired rounds of 200,000 calls, zero failures. One-minute load moved from 10.56 to 11.11. The earlier compiler looked up a byte string each time. The new one computes each immutable key's hash at module initialization and still verifies the live function and its wrapper every time.

Median paired cost in ns per outer call for a one-item array.

| Linked functions | Previous | Precomputed keys |
|---:|---:|---:|
| 1 | 13.89 | 10.14 |
| 2 | 26.27 | 16.01 |
| 4 | 50.05 | 28.29 |
| 8 | 99.71 | 58.48 |

Whole-call timings in ns with eight linked functions.

| Items | Previous median / p95 / max | Precomputed median / p95 / max | Paired median saved | Faster rounds |
|---:|---:|---:|---:|---:|
| 0 | 141.54 / 143.37 / 143.52 | 100.98 / 115.00 / 116.05 | 40.52 | 20/20 |
| 1 | 141.38 / 144.38 / 144.77 | 101.66 / 111.86 / 130.68 | 39.92 | 20/20 |
| 64 | 201.11 / 205.44 / 230.05 | 159.95 / 173.61 / 174.45 | 41.29 | 20/20 |

One check had a smaller benefit. With one item the whole-call median dropped from 56.33 to 52.89 ns, while p95 increased from 58.99 to 63.85 ns. The depth-zero medians were 42.13 and 42.75 ns. Measure again with representative names and workloads before using these figures to choose an inlining threshold.

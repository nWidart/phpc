# Inlining integer methods

**Result:** A pricing loop with 128 calls to a line method took 151.69 ns per batch of 128 lines, down from 4,594.85 ns in the prerequisite build. Stock PHP took 3,208.71 ns. A standalone getter returned to roughly stock speed. The empty loop regressed from 19.16 to 23.21 ns. Compile repeated work together and leave a direct property fetch in Zend.

**Setup:** On 2026-12-18, we compared stock PHP 8.4.29 NTS, phpc `3a32009` and phpc `bec9259` with the same [pricing class](method_calls.php). Apple M3 Max, 16 logical CPUs, macOS 27.2.1 arm64. One-minute load moved from 28.25 to 27.49. All variants used the installed CLI with `php -n`. The two phpc variants loaded reusable extensions built with the release compiler. No framework, OPcache or JIT.

**Status:** Current. These are warm method calls. The experiment excludes build time, process startup, cold requests and application I/O.

## What changed

In the prerequisite build, the only selected method was `rate()`. Each getter call entered PHP, called the native helper and checked the receiver and its property. The caller still dispatched every method in Zend.

The candidate leaves both the getter and its immediate caller `line()` in PHP when called directly. It expands both bodies inside `pair()` and `total()`, checks the receiver once and reuses the checked integer at each read site on subsequent iterations. One native call handles the whole pair or loop. An empty loop saves no inner dispatches but still pays for that call.

## Measurements

The [runner](method_calls.py) used 30 rounds. Every order of the three variants appeared five times. Each process ran the cases in table order, with 1,024 untimed warmup calls per case followed by 20,000 calls inside one `hrtime` interval. Each sample includes the caller loop and checksum addition. The table gives p50 / nearest-rank p95 / maximum in ns per **outer call**, calculated from the 30 batch averages. Maximums describe whole-batch slowdowns and cannot locate individual call stalls.

| Outer call | Stock PHP | Previous | Candidate | Wins vs previous |
| --- | ---: | ---: | ---: | ---: |
| Getter | 10.80 / 11.85 / 14.16 | 23.13 / 26.02 / 26.15 | 11.08 / 12.05 / 12.63 | 30/30 |
| One line | 23.17 / 24.98 / 25.21 | 34.77 / 36.39 / 38.84 | 23.00 / 25.30 / 25.79 | 30/30 |
| Pair | 57.25 / 60.51 / 61.92 | 92.72 / 98.81 / 100.73 | 46.64 / 49.09 / 63.33 | 30/30 |
| Empty loop | 18.46 / 21.80 / 22.23 | 19.16 / 20.90 / 21.20 | 23.21 / 24.65 / 25.91 | 0/30 |
| 1 iteration | 43.78 / 46.56 / 46.60 | 55.94 / 59.82 / 61.89 | 35.93 / 37.90 / 38.61 | 30/30 |
| 16 iterations | 425.14 / 438.77 / 449.03 | 602.91 / 629.38 / 825.72 | 49.31 / 52.06 / 54.96 | 30/30 |
| 128 iterations | 3,208.71 / 3,302.42 / 3,616.88 | 4,594.85 / 4,794.41 / 4,880.92 | 151.69 / 156.23 / 157.31 | 30/30 |

Treat the sub-nanosecond differences from stock PHP on the standalone getter and line method as noise. This experiment uses an initialized instance of the exact class with small integers. Frequent subclass calls or late overflows could cost more because the native helper must fall back.

## Reproduce

From the repository root at the candidate revision with both commits available, run the following. Both builds use the candidate fixture and runner.

~~~sh
base=$(mktemp -d)
git archive 3a32009 | tar -xf - -C "$base"
(cd "$base" && cargo build --release --locked)
cargo build --release --locked
python3 -B benchmarks/coverage/method_calls.py \
  --reference "$base/target/release/phpc" --phpc target/release/phpc \
  --rounds 30 --calls 20000 > "$base/methods.json"
~~~

The three untimed preflights check exact dispatch order. The previous build emits 149 getter traces. The candidate emits one trace for the pair and four for the loops. All 90 timed processes exited successfully with empty stderr. The runner independently checks every checksum, case order and timer. Its JSON retains raw samples, paired savings and host load. [Differential tests](../../tests/class_dispatch.rs) separately exercise overrides, invalid property reads and overflow replay.

# Pricing free-function wrappers

**Result:** Skipping native entry for a multiply and add cut median time from 16.02 to 9.31 ns per direct call. Stock PHP took 9.33 ns. Both simple leaf cases improved in all 30 pairs. The opt-in policy keeps callers that eliminate PHP calls. Larger callers showed little change, and an empty native loop still lost to stock PHP.

**Setup:** On 2026-12-18 we ran the [free-function fixture](free_calls.php) on an Apple M3 Max with 16 logical CPUs and macOS 27.2.1 arm64. One-minute load rose from 10.19 to 10.33. Stock PHP 8.4.29 NTS and both reusable builds ran with `php -n`. The builds used release compilers at `eb913e7` (default) and `f12c3e4` (cost model) and loaded their own extensions. No framework, OPcache or JIT.

**Status:** Current. These warm per-call timings exclude builds, startup and application I/O. They do not predict request throughput.

## Measurements

Each of the six possible orders ran five times. Each process warmed each case with 1,024 untimed calls and then measured 20,000 calls inside one `hrtime` interval, including caller loop and checksum addition. Values are p50 / nearest-rank p95 / maximum in ns per outer call across 30 batch averages. Maximums show slow batches and cannot identify individual call stalls.

| Outer call | Stock PHP | Default | Cost model | Wins vs default |
| --- | ---: | ---: | ---: | ---: |
| Multiply | 8.81 / 9.86 / 10.44 | 16.26 / 17.82 / 18.18 | 8.86 / 9.65 / 10.10 | 30/30 |
| Multiply and add | 9.33 / 10.11 / 10.75 | 16.02 / 17.56 / 17.73 | 9.31 / 11.61 / 12.33 | 30/30 |
| Line via helper | 17.46 / 18.60 / 18.84 | 16.07 / 17.30 / 17.79 | 15.90 / 17.01 / 17.61 | 17/30 |
| Pair | 42.18 / 43.46 / 43.54 | 16.48 / 17.92 / 18.13 | 15.84 / 17.96 / 22.33 | 21/30 |
| Empty loop | 14.21 / 15.26 / 16.02 | 18.19 / 20.17 / 20.69 | 18.09 / 19.54 / 22.83 | 14/30 |
| 1 iteration | 34.46 / 35.58 / 36.12 | 18.00 / 19.11 / 19.14 | 18.04 / 19.54 / 19.74 | 16/30 |
| 16 iterations | 319.30 / 325.48 / 325.98 | 27.43 / 28.32 / 28.36 | 26.87 / 29.80 / 33.12 | 18/30 |
| 128 iterations | 2,342.76 / 2,411.14 / 2,419.24 | 95.53 / 99.18 / 102.93 | 95.01 / 99.03 / 101.28 | 20/30 |

The one-iteration median rose by 0.04 ns. The pair and 16-iteration cases had higher worst batches despite slightly lower medians. These paths kept native entry in both builds. Treat small shifts on them as noise. The 128-iteration advantage over PHP already existed before the policy change. All 90 timed launches passed.

## Selection rule

The [fixture](free_calls.php) computes the same price in two ways. `direct` multiplies by seven and adds three. `line` calls `rate` for the multiplication. Both expand to the same arithmetic, but a native `line` also removes a PHP function call. An exploratory six-round run that suppressed both the leaf and its caller slowed `line` in all six pairs. That discarded policy is excluded from the table.

The tested policy suppresses only `rate` and `direct`. It keeps wrappers that eliminate calls, contain control flow or divide, and wrappers required to verify linked targets. The compiler still inlines the leaf into the pair and loop. [Differential tests](../../tests/cost_model.rs) cover dispatch, replay, error frames, remapping JSON indices and a late-loaded dependency.

## Reproduce

Run from the candidate revision. Both compilers use the candidate fixture and [runner](method_calls.py). The runner clears inherited `PHPC_*` variables and sets `PHPC_COST_MODEL=1` only for the candidate build.

~~~sh
base=$(mktemp -d)
git archive eb913e7 | tar -xf - -C "$base"
(cd "$base" && cargo build --release --locked)
cargo build --release --locked
python3 -B benchmarks/coverage/method_calls.py --free \
  --reference "$base/target/release/phpc" --phpc target/release/phpc \
  --rounds 30 --calls 20000 > "$base/free-calls.json"
~~~

The three untimed preflights verify the case order and checksums, including an exact trace of eight default native entries and six with the cost model. Each timed launch must have a successful exit, empty stderr, the expected checksums and positive elapsed times. The JSON includes raw samples, paired savings and host load.

# Guarding cross-class static calls

**Result:** For 128 calls to a static pricing helper per basket, the median fell from 2,307.26 ns on the prerequisite to 130.58 ns with the guarded loop. Stock PHP took 1,593.70 ns. Four or more trips won against both baselines at every tested size. An empty basket rose from 15.54 to 19.25 ns. One trip also regressed and two still lost to stock PHP.

**Setup:** On 2026-12-18 we ran the [fixture](static_calls.php) on an Apple M3 Max with 16 logical CPUs, macOS 27.2.1 arm64 and PHP 8.4.29 NTS. Stock PHP and the reusable builds ran with `php -n`, without a framework, OPcache or JIT. Each release compiler built its own extension with default entry selection. Both runs compared against `041d486`. One-minute load went from 14.66 to 13.78 for the guard probe at `dd53245` and 18.23 to 17.27 for the final cutoff at `349f428`.

**Status:** Current. These warm single-file probes measure one loaded helper class. They exclude compilation, cold startup, autoload and application I/O. Linked execution and fallback have [differential tests](../../tests/linked_calls.rs) but no separate latency measurements.

## Two-trip cutoff

Each cell gives p50 / nearest-rank p95 / maximum in ns per outer call across 30 batch averages. Maximums show slow batches, with no visibility into individual stalls. Wins count paired rounds. Treat small shifts on unchanged paths as noise.

| Outer call | Stock PHP | Prerequisite | Candidate | Wins vs prerequisite |
| --- | ---: | ---: | ---: | ---: |
| Direct helper | 10.71 / 12.31 / 12.40 | 16.86 / 18.40 / 19.64 | 17.13 / 19.46 / 19.48 | 11/30 |
| Single call via Basket | 20.34 / 21.32 / 23.10 | 27.32 / 29.05 / 31.47 | 27.47 / 29.20 / 29.54 | 15/30 |
| Empty arithmetic loop | 16.89 / 20.98 / 21.14 | 18.85 / 21.82 / 29.69 | 18.76 / 20.58 / 20.61 | 20/30 |
| 0 trips | 15.63 / 16.64 / 16.95 | 15.54 / 17.75 / 18.14 | 19.25 / 20.33 / 22.77 | 0/30 |
| 1 trip | 30.64 / 31.95 / 32.38 | 36.72 / 38.49 / 42.95 | 40.47 / 43.17 / 44.79 | 1/30 |
| 2 trips | 41.81 / 43.66 / 44.00 | 54.29 / 57.53 / 61.92 | 51.18 / 55.79 / 55.96 | 24/30 |
| 4 trips | 65.69 / 72.24 / 136.24 | 98.10 / 104.74 / 118.12 | 52.52 / 57.13 / 59.12 | 30/30 |
| 16 trips | 217.79 / 242.14 / 424.02 | 315.92 / 345.40 / 347.19 | 60.33 / 64.43 / 65.79 | 30/30 |
| 128 trips | 1593.70 / 1689.42 / 1999.77 | 2307.26 / 2365.38 / 2497.41 | 130.58 / 140.39 / 146.26 | 30/30 |

The prerequisite runs the caller in PHP and enters the native helper for each line. The final caller checks its limit in PHP. Zero or one trip keeps the original loop, with roughly 4 ns of extra median cost. Two trips are the first measured size where checking the live binding once beats repeated helper entry on the prerequisite. The margin is small and only 24 pairs won. Four trips are the first measured size that also beats stock PHP. Long loops benefit most because the lookup happens once.

Direct helper entry still costs more than stock PHP. Its wrapper identifies the live target and remains available to other callers. A one-off forwarding method stays in PHP. Neither path gained from the loop change.

## Cost of entering the guarded loop

The first run entered C even for zero trips. The empty arithmetic loop and empty cross-class loop use the same sum and bound. Their candidate medians differed by 26.30 ns (44.80 minus 18.50), an estimate of the binding check including code layout and call-site differences. The empty and one-trip regressions motivated the cutoff. The two runs had different host load and are separate comparisons.

| Outer call | Stock PHP | Prerequisite | Candidate | Wins vs prerequisite |
| --- | ---: | ---: | ---: | ---: |
| Direct helper | 10.54 / 12.00 / 12.14 | 16.87 / 19.16 / 19.58 | 16.80 / 19.32 / 19.41 | 16/30 |
| Single call via Basket | 20.13 / 21.85 / 23.51 | 27.28 / 30.09 / 30.16 | 26.77 / 28.55 / 29.06 | 19/30 |
| Empty arithmetic loop | 17.68 / 22.38 / 24.40 | 18.71 / 20.37 / 20.41 | 18.50 / 20.16 / 22.34 | 16/30 |
| 0 trips | 15.21 / 16.46 / 17.79 | 15.32 / 17.71 / 17.79 | 44.80 / 50.99 / 51.66 | 0/30 |
| 1 trip | 31.04 / 33.01 / 33.22 | 35.98 / 38.94 / 42.46 | 44.97 / 48.66 / 54.76 | 0/30 |
| 2 trips | 41.56 / 44.25 / 46.04 | 54.07 / 58.53 / 58.91 | 46.08 / 50.15 / 51.54 | 30/30 |
| 4 trips | 65.49 / 68.98 / 72.92 | 98.58 / 107.49 / 107.77 | 47.55 / 50.92 / 50.96 | 30/30 |
| 16 trips | 218.68 / 229.94 / 233.99 | 316.33 / 332.16 / 336.93 | 54.65 / 57.94 / 59.01 | 30/30 |
| 128 trips | 1573.29 / 1613.34 / 1629.81 | 2291.61 / 2428.11 / 2442.96 | 126.37 / 137.46 / 148.68 | 30/30 |

## Reproduce

Run from a clone containing all three commits. Use each candidate’s [runner](method_calls.py) because its expected trace depends on entry selection. The fixture is identical in both runs.

~~~sh
out=$(mktemp -d)
for rev in 041d486 dd53245 349f428; do
  mkdir "$out/$rev"
  git archive "$rev" | tar -xf - -C "$out/$rev"
  (cd "$out/$rev" && cargo build --release --locked)
done
for rev in dd53245 349f428; do
  python3 -B "$out/$rev/benchmarks/coverage/method_calls.py" --static \
    --reference "$out/041d486/target/release/phpc" \
    --phpc "$out/$rev/target/release/phpc" \
    --rounds 30 --calls 20000 > "$out/$rev.json"
done
~~~

Each run clears inherited `PHPC_*` settings and checks all three commands with one untimed call per case, including exact native traces for both builds. All six process orders run five times. Each process warms each case with 1,024 calls then times 20,000 calls with `hrtime`, including the outer loop and checksum addition. The driver validates case order, checksums, positive durations, exit status and empty timed stderr. All 180 timed launches passed. The JSON retains individual batches and paired differences.

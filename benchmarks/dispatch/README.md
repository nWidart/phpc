# Tiny arithmetic dispatch

From the repository root with the [baseline toolchain](../README.md), run

```sh
python3 benchmarks/dispatch/compare.py > /tmp/dispatch.json
# Optional, when available
python3 benchmarks/dispatch/compare.py --mode opcache > /tmp/dispatch-opcache.json
python3 benchmarks/dispatch/compare.py --mode jit > /tmp/dispatch-jit.json
```

Each invocation builds [arithmetic.php](../arithmetic.php) once with release
`phpc`. The four loops accumulate `($i & 255) * 3` using inline PHP, the
original typed PHP functions, the generated PHP wrappers, or direct calls
to the same extension. The runner reads the qualified names from the wrappers
in `main.php` and writes literal calls into a temporary copy of the source.
Only wrappers and direct calls load the extension.

The [baseline runner](../run.py) checks mode and checksums for every process.
Preflight requires a one-iteration result of 3 with exactly two native trace
lines (multiply then add) or silence for PHP and inline, followed by a full
untraced batch. A failed preflight aborts timing. Check `failed` and exit status.
Each failed measured process costs a round of samples in its row.

Defaults are four rounds in alternating forward and reverse order, one process
per case per round, three discarded warmups and ten measured batches of 200,000
iterations per process. Timing excludes startup, loading, tracing and validation.
JSON includes raw batch durations, nearest-rank percentiles and the median
(average of the middle two for even counts) and p95 divided by iterations.
These are batch averages per iteration, not individual call latencies.

## Local result

Base `8c5e005`, macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS. Median / p95
in ns per iteration, 40 batches per cell. All checks passed with zero failures.
One-minute load before and after each run is shown at right.

| Mode | Inline | PHP functions | Wrappers | Direct helpers | Load |
|---|---:|---:|---:|---:|---:|
| Plain | 4.38 / 4.67 | 20.38 / 22.96 | 39.96 / 42.42 | 14.61 / 15.42 | 11.23 → 11.13 |
| OPcache | 3.18 / 6.51 | 18.36 / 27.14 | 41.26 / 48.69 | 14.04 / 19.09 | 11.13 → 10.64 |
| Tracing JIT | 0.55 / 0.85 | 7.40 / 8.16 | 14.87 / 16.01 | 7.14 / 8.09 | 10.64 → 10.64 |

Plain PHP took 1.96× as long through wrappers as through the original functions.
The wrappers retain both typed PHP calls and add two internal calls with
argument parsing, checked arithmetic and a null check for fallback. Bypassing
the wrappers saved about 25 ns per iteration while running the same helpers.
This points to the cost of stacking calls around two tiny operations. The
comparison cannot price each check separately. Direct calls omit PHP fallback
on overflow, so this control applies only to these in-range inputs.

Host contention can affect tails. The slowest OPcache wrapper batch took
10.88 ms versus an 8.25 ms median. JIT status confirms enablement only.
Repeat before interpreting small differences or extrapolating to larger kernels.

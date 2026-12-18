# Tiny arithmetic dispatch

**Result:** Before whole-loop compilation, plain PHP took 38.84 ns per iteration through the native wrappers vs 20.50 ns through the original PHP functions, 1.89× as long. Direct helper calls took 14.91 ns but omit overflow fallback.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, release `e3085db`.\
**Status:** Historical: superseded by [Whole-loop results](../loops.md).

From the repository root with the [baseline toolchain](../methodology.md), run

```sh
python3 benchmarks/dispatch/compare.py > /tmp/dispatch.json
# Optional, when available
python3 benchmarks/dispatch/compare.py --mode opcache > /tmp/dispatch-opcache.json
python3 benchmarks/dispatch/compare.py --mode jit > /tmp/dispatch-jit.json
```

Each invocation builds [arithmetic.php](../arithmetic.php) with release
`phpc` for the whole native loop (`batch`) and builds a temporary copy with a
standalone `;` before `batch` to keep just the two arithmetic wrappers
(`wrappers`). The `direct` case uses the wrapper build's extension and writes
its qualified helper names as literal calls in a temporary PHP loop. This
avoids variable function lookup inside the loop. The original typed PHP
functions (`php`) and inline arithmetic (`inline`) run without an extension.
All five cases accumulate `($i & 255) * 3`.

The [baseline runner](../run.py) checks mode and checksums for every process.
Preflight traces two batches of 257 iterations, using the full requested
iteration count for `batch` if larger. Wrappers and direct helpers
must trace multiply then add on every iteration, the native loop must trace
`phpc_native_2 native` once per batch, and PHP and inline must stay silent.
The JSON `trace` field shows the pattern for `batch(1)`. Two untraced batches
at the requested size follow. A failed preflight aborts timing. Check `failed`
and exit status.
Each failed measured process costs a round of samples in its row.

Defaults are four rounds in alternating forward and reverse order, one process
per case per round, three discarded warmups and ten measured batches of 200,000
iterations per process. Timing excludes startup, loading, tracing and validation.
JSON includes raw batch durations, nearest-rank percentiles and the median
(average of the middle two for even counts) and p95 divided by iterations.
These are batch averages per iteration, not individual call latencies.

## Historical result before whole-loop compilation

Release `e3085db`, macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS. Median / p95
in ns per iteration, 40 batches per cell. All 480 measured samples passed.
One-minute load before and after each run is shown at right.

| Mode | Inline | PHP functions | Wrappers | Direct helpers | Load |
|---|---:|---:|---:|---:|---:|
| Plain | 4.44 / 5.05 | 20.50 / 21.73 | 38.84 / 40.26 | 14.91 / 15.59 | 19.74 → 19.74 |
| OPcache | 3.10 / 3.36 | 18.22 / 20.00 | 38.44 / 39.90 | 13.79 / 14.52 | 19.74 → 19.20 |
| Tracing JIT | 0.55 / 0.95 | 7.23 / 8.42 | 14.63 / 15.40 | 7.29 / 7.94 | 19.20 → 19.20 |

Plain PHP took 1.89× as long through wrappers as through the original functions.
The wrappers retain both typed PHP calls and add two internal calls with
argument parsing, checked arithmetic and a null check for fallback. Bypassing
the wrappers saved about 24 ns per iteration while running the same helpers.
This points to the cost of stacking calls around two tiny operations. The
comparison cannot price each check separately. Direct calls omit PHP fallback
on overflow, so this control applies only to these in-range inputs.

Host contention can affect tails. The slowest OPcache wrapper batch took
8.67 ms versus a 7.69 ms median. JIT status confirms enablement only.
Repeat before interpreting small differences or extrapolating to larger kernels.

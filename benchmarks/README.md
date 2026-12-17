# Local release comparison

See the [measured baseline](results.md) for a run on Apple silicon.

From the repository root, use Python 3.9+ (standard library) and the project's
usual Rust, C, PHP CLI and matching `php-config` toolchain on macOS or Linux.
Use an idle machine, keep the same checkout and toolchain for a comparison,
and save the commit ID alongside the JSON outside the repository.

```sh
python3 benchmarks/run.py > /tmp/php-hybrid.json
# Quick smoke test
python3 benchmarks/run.py --cold 2 --rounds 1 --warmups 1 --samples 2 --iterations 2000
```

The runner invokes `cargo build --release --locked` once and uses the reported
executable to build each fixture once into a temporary directory. It compares
the source (`stock`) with that reusable `main.php` (`build`). Only the arithmetic
build loads `native.so`. The dynamic control performs the same sum using array
lookups and closures and must build without an extension. Both compute the sum
of `3 * (i & 255)` for i from 1 through the iteration count.

## What is timed

- **Cold** runs 20 fresh processes per side (`--cold`), alternating launch
  order each round. Each runs the entry script directly for one iteration.
  Wall time includes process creation, PHP startup, script compilation,
  output capture and shutdown. OS file caches may already be warm.
- **Warm** runs two separate processes per side (`--rounds`), reversing order
  each round. Each loads its fixture once, discards three batches (`--warmups`)
  and measures ten batches (`--samples`) of 50,000 iterations (`--iterations`)
  using PHP's monotonic clock around each batch. This excludes startup, loading,
  result checks and JSON output. There is no shared cache across CLI processes.
- The runner uses `php -n` with process-local settings. It probes plain PHP,
  OPcache without JIT, and OPcache with tracing JIT. File update protection is
  zero for the fresh builds. The probe and every warm process check OPcache
  status, whether the script is actually cached, and JIT's `on` flag. Cold
  uses the same validated flags. JIT being on does not establish that it
  compiled any particular function.

Before timing each pair, the runner checks cold and warm one-iteration output
and exact `PHPC_TRACE=1` stderr (native multiply then add for built arithmetic,
silence otherwise), then checks a full untraced batch. It removes inherited
`PHPC_TRACE` for untraced runs. Every sample and warmup must produce the
expected result with a successful exit and empty stderr.

## Reading the JSON

- `modes` records commands and observed flags or an `unsupported` reason.
  Unsupported optional modes are skipped. A failed plain probe, fixture build,
  preflight or sample gives a nonzero exit. Failed preflight skips both sides
  of that pair. Check `failed` before using the results.
- `cargo_build_ns` can include incremental reuse. Each fixture's `build_ns`
  covers one fresh `phpc build`, including tokenization and any C compilation.
  `total_bytes` includes generated C, while `runtime_bytes` counts only
  `main.php` and any `native.so`. PHP itself is excluded.
- Under `fixtures → arithmetic|dynamic → modes → plain|opcache|jit → cold|warm
  → stock|build`, compare matching rows. `samples_ns` contains successful
  process or batch latencies in run order. Percentiles use nearest rank
  (p100 is maximum). With 20 samples p99 is also the maximum. Increase counts
  for tail estimates. `iterations_per_second` divides total successful iterations
  by their summed elapsed time. For cold runs this equals launches per second.
- A failed or timed-out process (60 seconds) loses all its measured samples.
  `failures` counts those samples and `errors` lists the affected rounds.
  `load_before` and `load_after` are host 1/5/15-minute load averages.
  These microbenchmarks measure this arithmetic boundary and its control only.

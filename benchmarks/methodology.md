# Benchmark methodology

This page describes the default runner, [`benchmarks/run.py`](run.py). It times two microbenchmark fixtures, records what it observed and writes one JSON report. Other runners, such as the [checkout](checkout/README.md) and [dispatch](dispatch/README.md) comparisons, reuse its process and probe helpers. The [historical baseline](results.md) and the [whole-loop results](loops.md#startup-and-dynamic-control) come from this runner.

## Requirements

Run from the repository root. Use Python 3.9+ (standard library only) and the project's usual Rust, C, PHP CLI and matching `php-config` toolchain on macOS or Linux. Use an idle machine. Keep the same checkout and toolchain for a comparison. Save the commit ID alongside the JSON, outside the repository.

```sh
python3 benchmarks/run.py > /tmp/phpc.json
# Quick smoke test
python3 benchmarks/run.py --cold 2 --rounds 1 --warmups 1 --samples 2 --iterations 2000
```

The runner builds phpc with `cargo build --release --locked`. To time a prebuilt compiler instead, such as one from an older commit, set `PHPC_BINARY` to its path. The [PR benchmarks](ci/README.md) use this to run the same harness against base and head.

## Fixtures

The runner invokes `cargo build --release --locked` once. It uses the reported executable to build each variant once in a temporary directory. Both fixtures sum `3 * (i & 255)` for i from 1 through the iteration count.

- Arithmetic compares the original PHP (`stock`), native multiply and add via
  PHP wrappers (`wrappers`), and the whole native loop (`batch`). The wrapper
  control inserts a standalone `;` between `multiply` and `batch` in a temporary
  copy. This stops prefix recognition without changing the loop. Both builds
  set `PHPC_COST_MODEL=0`, because the default
  [cost rule](https://nwidart.github.io/phpc/explanation/function-discovery/#scalar-entry-costs)
  leaves one-operation wrappers in Zend. Compilers older than that default
  already select them. Each build loads its own `native.so`. The [dispatch comparison](dispatch/README.md)
  also measures inline PHP and direct helper calls.
- Dynamic compares the original PHP (`stock`) with its reusable `main.php`
  (`build`), built with the compiler's default settings. PHP performs the
  array lookups and calls the two typed arrows. Before timing the build, the
  runner inspects the fixture with the selected compiler. When it selects both
  arrows, the runner requires `native.so` and loads it for the build. A
  compiler that selects neither arrow must produce a Zend-only build. This
  covers early compilers and current ones, whose default cost rule keeps both
  one-operation arrows in Zend. A partial selection or different helper mapping
  fails the run. Inspection time is excluded from `build_ns`.

## What is timed

- **Cold** runs 20 fresh processes per case (`--cold`), reversing launch
  order each round. Each runs the entry script directly for one iteration.
  Wall time includes process creation, PHP startup, script compilation,
  output capture and shutdown. OS file caches may already be warm.
- **Warm** runs two separate processes per case (`--rounds`), reversing order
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

## Checks before timing

The runner traces the one-iteration cold script and two warm batches of 257
iterations each, crossing the byte mask boundary. For `batch` it traces the
full requested iteration count if larger. Exact stderr must show native
multiply then add per iteration for `wrappers` and compiled dynamic arrows,
one `phpc_native_2 native` line per batch for `batch`, and silence for stock
and Zend-only cases. It then checks two untraced batches at the requested size.
All runs check the result, including every warmup. Untraced runs remove
inherited `PHPC_TRACE` and require a successful exit and empty stderr.

## Reading the JSON

- `modes` records commands and observed flags or an `unsupported` reason.
  Unsupported optional modes are skipped. A failed plain probe, fixture build,
  preflight or sample gives a nonzero exit. Failed preflight skips timing
  for that fixture and mode. Check `failed` before using the results.
- `cargo_build_ns` can include incremental reuse. Each fixture lists variants
  under `builds`. Their `build_ns` covers one fresh `phpc build`, including
  tokenization and any C compilation.
  `total_bytes` includes generated C, while `runtime_bytes` counts only
  `main.php` and any `native.so`. PHP itself is excluded. `expected_build_trace`
  describes a single call to `batch(1)`. Check this field when comparing
  dynamic rows across compiler revisions. The historical Zend-only control
  had no native calls.
- Under `fixtures → arithmetic|dynamic → modes → plain|opcache|jit → cold|warm
  → case`, compare matching rows. `samples_ns` contains successful
  process or batch latencies in run order. Percentiles use nearest rank
  (p100 is maximum). With 20 samples p99 is also the maximum. Increase counts
  for tail estimates. `iterations_per_second` divides total successful iterations
  by their summed elapsed time. For cold runs this equals launches per second.
- A failed or timed-out process (60 seconds) loses all its measured samples.
  `failures` counts those samples and `errors` lists the affected rounds.
  `load_before` and `load_after` are host 1/5/15-minute load averages.

These microbenchmarks measure this arithmetic boundary and its control only.

Run `python3 -B benchmarks/test_run.py` to check dynamic plan, artifact
and trace validation without building PHP or the compiler.

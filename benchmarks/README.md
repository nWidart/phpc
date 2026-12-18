# Local release comparison

The [FrankenPHP embed comparison](frankenphp.md) measures standalone checkout startup and buffered batches.

See the [Symfony Console and Laravel benchmark](frameworks.md) for automatic Composer packaging, standalone relocation, fresh CLI launches, warm HTTP requests and native method dispatch.

The [integer array comparison](../docs/integer-reductions.md#measure-warm-execution) tests native loops over prebuilt values and a late fallback to PHP.

The [batch comparison](checkout/batch.md) includes fresh JSON orders, validation, pricing and output in a single process. The [checkout benchmark](checkout/README.md) compares pricing prebuilt PHP arrays and launching a JSON CLI. See the [whole-loop results and order-size experiment](loops.md) for measured speedups, short-loop costs and startup. The [historical baseline](results.md) measured wrappers before whole-loop compilation.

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
executable to build each variant once in a temporary directory. Both fixtures
sum `3 * (i & 255)` for i from 1 through the iteration count.

- Arithmetic compares the original PHP (`stock`), native multiply and add via
  PHP wrappers (`wrappers`), and the whole native loop (`batch`). The wrapper
  control inserts a standalone `;` between `multiply` and `batch` in a temporary
  copy. This stops prefix recognition without changing the loop. Each build
  loads its own `native.so`. The [dispatch comparison](dispatch/README.md)
  also measures inline PHP and direct helper calls.
- Dynamic compares the original PHP (`stock`) with its reusable `main.php`
  (`build`). Both use array lookups and closures and run without an extension.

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

Before timing, the runner traces the one-iteration cold script and two warm
batches of 257 iterations each, crossing the byte mask boundary. For `batch`
it traces the full requested iteration count if larger. Exact stderr
must show native multiply then add per iteration for `wrappers`, one
`phpc_native_2 native` line per batch for `batch`, and silence otherwise.
It then checks two untraced batches at the requested size. All runs check the
result, including every warmup. Untraced runs remove inherited `PHPC_TRACE`
and require a successful exit and empty stderr.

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
  describes a single call to `batch(1)`.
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

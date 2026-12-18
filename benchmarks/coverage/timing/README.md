# Time inside generated helpers

[diagnose.py](diagnose.py) answers how much of one instrumented CLI execution
fell inside successful and failed helper attempts. A single loop can account
for one call in [call coverage](../apps/README.md) and still do substantial
work. Use the two diagnostics separately. These fractions describe only the
instrumented execution. They cannot establish a speedup or predict the exact
share of an uninstrumented run.

## Run

From the repository root, use Python 3.9+, Composer 2, a C compiler and
matching 64-bit PHP 8.3 or 8.4 NTS and `php-config` on PATH. PHP needs
tokenizer under `php -n`. Omit `COMPOSER_DISABLE_NETWORK=1` on a cold cache.

```sh
cargo build --release --locked
COMPOSER_DISABLE_NETWORK=1 composer install --working-dir=benchmarks/coverage/apps \
  --prefer-dist --no-dev --no-plugins --no-scripts --no-interaction
python3 -B benchmarks/coverage/timing/test_diagnose.py -v
python3 -B benchmarks/coverage/timing/diagnose.py > target/helper-time.json
```

The tests skip live checks without the release binary or installed dependencies.
The diagnostic requires the locked packages. Use `--phpc PATH` to select a
compiler. All builds and source copies are temporary. Only the diagnostic
copy of generated C includes [probe.h](probe.h). No observer is loaded.

## Read the JSON

Each entry under `diagnostics` has a `default` and a `cost_model` run. Each
uses one fresh process without warmup. Times are monotonic elapsed nanoseconds
from Zend's high-resolution clock, including any scheduling stalls.

- `window_ns` starts in the probe immediately before PHP requires the entry
  and ends in the probe immediately after it returns. It includes the boundary
  calls' return and entry overhead, file loading, parsing, Composer autoloading,
  PHP execution and application output. Process startup, extension loading,
  shutdown, calibration and writing the diagnostic are outside the window.
- `helpers` uses numeric build IDs. Each bracket covers a generated C handler
  from before parameter parsing through construction of its return value.
  `native_ns` sums successful intervals. `fallback_ns` sums failed attempts
  returning the null sentinel. The corresponding counts are `native` and
  `fallback`. The two shares divide these totals by the same `window_ns`.
- `replay` counts decoder calls that skip a second attempt after an outer
  failure. A marker at the generated skip branch distinguishes this null
  return. The skipped interval contributes to neither numerator. Inlined
  work belongs to its enclosing handler. Nested handlers invalidate the run.
- `remainder_ns` is the window minus both interval totals. It includes PHP
  wrappers, argument evaluation, Zend dispatch, original PHP execution after
  fallback, skipped decoders, other extensions and probe bookkeeping. With
  zero helpers the entire window remains here.
- `calibration` runs 10,000 back-to-back clock pairs after the window.
  `empty_mean_ns` is the mean interval between reads. `pair_loop_mean_ns`
  includes both reads and loop accounting per pair. Compare a helper's mean
  interval with the empty interval before interpreting tiny calls. A clock
  tick can exceed a helper's duration. Zero measured time can accompany a
  positive count. Neither estimate captures all probe or code generation
  effects, so no correction is subtracted.

## Parity checks

The driver clears inherited `PHPC_*` settings. It checks stock stdout byte
for byte against the ordinary build, a separate `PHPC_TRACE=1` execution
of that build, and the timed build. Only the last execution uses the clock
brackets. Every process must exit successfully. Unexpected diagnostics,
changed helper layouts, unknown IDs, per-helper count mismatches and invalid
time accounting fail the run. The report excludes arguments, return values,
source paths and application output. The CLI suppresses child diagnostics on
failure. Use the fixed fixtures only, with one synchronous entry per process.

The matrix runs all four [Composer workloads](../apps/README.md) and checks
the following controls under both policies.

- [loop.php](loop.php) completes one million iterations in one native call.
- [control.php](../apps/control.php) exercises a tiny increment selected only
  by default and a doubling helper that succeeds once and overflows once.
  PHP re-executes the original body and catches the return type error.
- A temporary entry uses the [checkout functions](../../../examples/checkout/checkout.php)
  with valid and malformed JSON. Expect one success, one failure and one
  decoder replay.
- [zero.php](zero.php) defines a PHP function with a helper-like name and
  must produce no helper rows.

[Negative tests](test_diagnose.py) also inject nested dispatch into disposable
C, corrupt counts and calibration, and simulate output drift and child failures.

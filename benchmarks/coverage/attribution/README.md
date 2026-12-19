# Attribute CLI application time

[attribute.py](attribute.py) pairs an ordinary compiled process with a disposable
build using the [native timing probe](../timing/README.md). It asks how much of
one observed application entry ran inside generated C handlers. A single call
can run a whole loop, so [call coverage](../apps/README.md) answers a different
question. The [ten-fixture report](results.md) compares both policies and
quantifies first-launch stalls and repeat variation.

## Reproduce the smoke check

Use Python 3.9+, Composer 2, a C compiler and matching 64-bit PHP 8.3 or 8.4
NTS and `php-config` on PATH. PHP needs tokenizer under `php -n`. From the
repository root, build phpc and run the tests.

```sh
export CARGO_BUILD_JOBS=2 RUST_TEST_THREADS=2
cargo build --release --locked
python3 -B benchmarks/coverage/attribution/test_attribute.py -v
```

With a populated Composer cache the tool installs the locked packages offline
in a temporary copy if the coverage fixtures have no vendor directory. For a
cold cache, first run the following command where network access is available.

```sh
composer install --working-dir=benchmarks/coverage/apps --prefer-dist \
  --no-dev --no-plugins --no-scripts --no-interaction
```

The runner compares installed package names, versions and distribution references
with [composer.lock](../apps/composer.lock). It leaves the original fixtures
alone. The tests run synthetic checks without a compiler. The release binary
enables one live pair per build. Install Python's `jsonschema>=4.18` to validate
that document too, or run the tests in a temporary environment with
`uv run --no-project --with 'jsonschema>=4.18' python -B benchmarks/coverage/attribution/test_attribute.py -v`.
The [probe tests](../timing/test_diagnose.py) include a live nested-handler
rejection test.

To inspect one raw document, run the CLI directly.

```sh
python3 -B benchmarks/coverage/attribution/attribute.py \
  --phpc target/release/phpc > target/attribution.json
```

## What must pass

Each entry gets a stock PHP oracle and two `phpc build --composer` builds
(default, then `PHPC_COST_MODEL=1`). Every run uses a fresh `php -n` process.
Inherited `PHPC_*` settings are cleared. Only a separate ordinary-build
preflight sets `PHPC_TRACE=1`. Every child must exit zero. The trace preflight,
ordinary process and timed process must match stock stdout byte for byte.
Unexpected diagnostics, helper selections, trace order, counts or impossible
time totals fail the entire document. The timed probe checks per-ID counts
against the preflight. It cannot verify event order inside the timed process.

- [Arithmetic](../../arithmetic.php) and [dynamic dispatch](../../dynamic.php)
  use the same 257 iterations and independently checked checksum. The first
  dispatches one compiled batch. The second calls multiply then add on every
  iteration by default. The cost model selects neither closure.
- [The large loop](../timing/loop.php) must dispatch once. The
  [helper-like PHP name](../timing/zero.php) must yield no helpers or events.
- [Overflow](../apps/control.php) requires success, failure and the original
  return type error. The [checkout](../../../examples/checkout/checkout.php)
  control requires a valid result, malformed JSON error, failed outer attempt
  and skipped decoder. These assertions detect missing fallback even if both
  trace and probe lose events.
- The four [locked applications](../apps/README.md) exercise Monolog,
  PHP-Parser and two Guzzle PSR-7 paths. Their own result checks stay enabled.
  PHP-Parser is silent under both policies. Monolog mixes PHP with two helper
  calls. The cost model removes the helpers from both Guzzle entries.

## Read the data

[Schema v1](schema.json) describes the JSON document. The root identifies PHP,
compiler and lockfile. Each case records source and stock stdout hashes. Each
build records its ordered trace hash and symbols indexed by numeric helper ID.
The hashes use SHA-256. A successful document certifies the checks above.
No child output, arguments or machine paths are included.

Each sample splits the observed wall time into two parts, then breaks down
the entry window. All durations use elapsed nanoseconds.

```text
instrumented_wall_ns = outside_window_ns + window_ns
window_ns = native_ns + failed_attempt_ns + remainder_ns
observer_delta_ns = instrumented_wall_ns - uninstrumented_wall_ns
```

- **Window.** The denominator for all three shares is `window_ns` in the
  instrumented process. The monotonic clock brackets the entry require,
  including loading, Composer autoloading, execution and output. For the
  matched batches it also includes the batch invocation and checksum output.
- **Attempts.** `native_ns` covers successful handlers. `failed_attempt_ns`
  covers handlers returning the null fallback sentinel, including any work
  before the failing check. Both include parameter parsing and return
  construction. `guard_only_ns` and the duration of subsequent PHP execution
  (`php_fallback_ns`) are unknown and stay null. Per-helper rows break down
  the totals. Inlined work belongs to its outer handler. The probe rejects
  nested handlers. A replay counts a skipped decoder, never another attempt.
- **Remainder.** This includes wrappers, PHP fallback, skipped decoders,
  dispatch, loading, other application code and probe bookkeeping. Its
  components cannot be separated by these hooks. A silent build has a full
  remainder. A positive call count may have zero time at clock resolution.
- **Wall and observer cost.** Python times each child invocation from before
  environment setup through process exit, pipe capture and output checks.
  The ordinary compiled build has no probe or trace. Time outside the observed
  entry includes launch, module loading, shutdown, harness work and probe
  calibration and reporting. The signed paired delta includes those observer
  effects, scheduling and cache noise. It can be negative. Calibration reports
  empty intervals and clock-pair loop costs after the window. No correction
  is subtracted. These observations cannot establish an uninstrumented native
  share or a speedup.

The default is one pair, ordinary first. For repeated measurements,
`--rounds N` retains all pairs in order and alternates which process runs first
within each build. Use an even N for balance. There is no in-process warmup.
Stock and trace preflights can warm filesystem caches. Keep fixture and
toolchain hashes, policies and boundaries matched, record host load and
revisions, and review raw pairs before publishing a report and website record.

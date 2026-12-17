# End-to-end checkout batches

Run from the repository root with the [benchmark toolchain](../README.md)
and 64-bit PHP. Record the commit alongside the JSON and use an idle host.

~~~sh
python3 benchmarks/checkout/batch.py > /tmp/checkout-batch.json
# Quick check
python3 benchmarks/checkout/batch.py --sizes 1 32 --rounds 2
~~~

To include the [macOS standalone](../../docs/standalone.md), supply a trusted
build of the same checkout script. Use a fresh executable path.

~~~sh
cargo build --release --locked
target/release/phpc standalone examples/checkout/checkout.php target/my-batch
python3 benchmarks/checkout/batch.py --standalone target/my-batch > /tmp/checkout-batch-mac.json
~~~

## Workload and timing

Each process receives 1, 1,000 or 10,000 orders by default. The stream starts
with the [sample order](../../examples/checkout/order.json), then cycles through
64 carts from [compare.py](compare.py), interleaving 1, 4, 16 and 64 item
lines. Prices, quantities and discounts vary deterministically. Each order
is one compact JSON object followed by LF. The first output must be
`{"total_cents":5359}` followed by LF. The runner computes every total with
`compare.total` and compares the entire output byte for byte in input order.

The runner builds [checkout.php](../../examples/checkout/checkout.php) once
with the release compiler. Each round runs the original script and the
reusable build under both plain PHP and tracing JIT, plus one standalone
case if supplied. All invoke `--batch`. Launch order reverses each round.
The default is 20 rounds per size.

Each wall time spans a fresh process, startup and extension loading, stdin
transfer, JSON decoding, order validation, pricing, JSON encoding, output
capture and shutdown. It includes standalone cache verification where
applicable. Build time, Python fixture generation, preflights and Python
result checks are outside the timer. OS file caches may be warm.

For each size the standalone gets a new private `TMPDIR`. Its first untraced
launch runs the same batch and includes extraction. This full first-run time
is reported separately as `first_standalone_ns`. The traced preflight and
timed rounds reuse that directory.

## Checks and report

- `modes` records PHP flags and [probe](../warm.php) results with and without
  the native extension. The probe checks OPcache, caching of the probe script
  and JIT enablement. It cannot establish which checkout code the JIT compiled.
  The standalone uses its embedded runtime and has no separate mode probe.
- Every case must pass a `PHPC_TRACE=1` preflight at the requested size.
  The single-order case also checks two orders without tracing to catch
  CLIs that ignore `--batch`. Stock must be
  silent on stderr. Compiled variants must emit exactly one
  `phpc_native_1 native` line per order. All other launches remove inherited
  tracing and require empty stderr. Every launch requires exit zero and
  exact stdout.
- Check `failed` first. Build, probe, preflight or sample failures set it
  and return nonzero. A failed probe skips that mode. A failed first launch
  or trace skips that case for the size and appears in `preflight_errors`.
  Timed errors, including 60-second timeouts, appear in `failures` and
  `errors` by round. Failed launches contribute no timing.
- Under `batches` → order count → `rows`, compare `plain_stock` with
  `plain_native` and `jit_stock` with `jit_native`. The optional `standalone`
  row appears once per size. `samples_ns` lists successful whole-process
  durations in launch order. `p50_ns`, `p95_ns` and `p100_ns` (maximum)
  use nearest rank. With 20 rounds p99 equals max. `iterations_per_second`
  divides successful orders by summed process time. `load_before` and
  `load_after` give host load averages over 1, 5 and 15 minutes.

# End-to-end checkout batches

**Result:** With native pricing alone, 50,000 orders took 419.21 ms at p50 vs 454.56 ms in plain PHP, 7.8% less. With tracing JIT the difference was under 1%. JSON decoding, not pricing, dominated the loop: about 57% of the plain native loop vs about 4% for pricing.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, release compiler and example `d9dad0b`.\
**Status:** Historical: superseded by [Duplicate JSON keys and validation errors](duplicates.md).

Run from the repository root with the [benchmark toolchain](../methodology.md)
and 64-bit PHP. Record the commit alongside the JSON and use an idle host.

~~~sh
python3 benchmarks/checkout/batch.py > /tmp/checkout-batch.json
# Quick check
python3 benchmarks/checkout/batch.py --sizes 1 32 --rounds 2
~~~

To include the [macOS standalone](https://nwidart.github.io/phpc/guides/executable/#macos-launcher), supply a trusted
build of the same checkout script. Use a fresh executable path.

~~~sh
cargo build --release --locked
target/release/phpc standalone examples/checkout/checkout.php target/my-batch
python3 benchmarks/checkout/batch.py --standalone target/my-batch > /tmp/checkout-batch-mac.json
~~~

See [duplicate keys and validation errors](duplicates.md) for the latest comparison. Earlier experiments covered [escaped keys and fallback](fallback.md), [response and output](output.md), [input and metadata](input.md) and [the original decoder](json.md).

## Workload and timing

Each process receives 1, 1,000 or 10,000 orders by default. The stream starts
with the [sample order](../../examples/checkout/order.json), then cycles through
64 carts from [compare.py](compare.py), interleaving 1, 4, 16 and 64 item
lines. Prices, quantities and discounts vary deterministically. Each order
is one compact JSON object followed by LF. The first output must be
`{"total_cents":5359}` followed by LF. The runner computes every total with
`compare.total` and compares the entire output byte for byte in input order.

The runner builds [checkout.php](../../examples/checkout/checkout.php) three times
with the release compiler. Each round runs four variants under plain PHP and
again under PHP's tracing JIT. An optional standalone runs once per round.
All invoke `--batch`. Launch order reverses each round. The default is 20 rounds per size.

- `stock` runs the original PHP script.
- `pricing` inserts an empty statement immediately before `priceOrder` in a temporary copy. This ends the compiler's eligible prefix after `checkout`. PHP decodes and validates the input.
- `decoder` stops before `orderResponse`. It compiles decoding, guards and pricing. PHP creates the array, calls `json_encode` and adds LF.
- `native` also compiles the successful JSON response. The standalone uses the same optimization with its own packaged runtime.

The default writes immediately. Add `--buffered` to `batch.py` or `stages.py` for 64 KiB output blocks. To run both in alternating order use `batch.py --compare-output`. Buffered row names then start with `buffered_`. The standalone pair shares a runtime cache. An optional `--baseline DIR` loads a trusted reusable build from before native encoding as an immediate-only control called `previous_decoder`.

Use `--extra-every N` to append an ignored `"note":"gift"` field to every Nth order in every variant. Zero disables it, 1 adds metadata to every order and 7 rotates across all 64 carts. The report includes the number of such orders in `extra_orders`. Add `--escaped-extra` to spell the same key with a Unicode escape. For a late miss use the invalid final discount case in [fallback.py](fallback.py) with `--duplicates`.

Both `batch.py` and `stages.py` accept three stdin modes. Each sends the same bytes and captures both output streams.

- `--input pipe` is the historical default. Python's `subprocess.run(input=...)` controls write sizes.
- `--input bulk` starts a writer thread that sends up to 64 KiB at a time, handling short writes. Wall time includes thread startup and shutdown. The child still receives a pipe.
- `--input file` writes a temporary file before timing and opens it afresh for each launch. OS caches may be warm. This measures redirected stdin without a concurrent writer.

Run `python3 -B benchmarks/checkout/test_batch.py` to check trace expectations, repeated reads, output draining and early writer shutdown.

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
  silent on stderr. Pricing alone must emit `phpc_native_1 native` once per order.
  The decoder control must emit `phpc_native_2 native`, and the full build and standalone
  must emit `phpc_native_3 native` once per order including escaped metadata.
  Only the historical `previous_decoder` control expects `phpc_native_2 fallback`
  and `phpc_native_1 native` for an escaped key. The runner checks the exact sequence.
  Untraced launches remove inherited tracing and require empty stderr. Every launch requires exit zero and
  exact stdout.
- Check `failed` first. Build, probe, preflight or sample failures set it
  and return nonzero. A failed probe skips that mode. A failed first launch
  or trace skips that case for the size and appears in `preflight_errors`.
  Timed errors, including 60-second timeouts, appear in `failures` and
  `errors` by round. Failed launches contribute no timing.
- Under `batches` → order count → `rows`, compare `plain_stock` with
  `plain_pricing`, `plain_decoder` and `plain_native`, then repeat for `jit_*`. The optional `standalone`
  row appears once per output mode per size. `samples_ns` lists successful whole-process
  durations in launch order. `p50_ns`, `p95_ns` and `p100_ns` (maximum)
  use nearest rank. With 20 rounds p99 equals max. `iterations_per_second`
  divides successful orders by summed process time. `load_before` and
  `load_after` give host load averages over 1, 5 and 15 minutes.

## Historical results with native pricing alone

Release compiler and example `d9dad0b`, macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS. The default run used the standalone option. A second run added `--sizes 50000`. Both ran 20 rounds per case. All 400 timed processes passed, as did their preflights. The one-minute load average went from 18.75 to 14.56 during the first run and from 12.38 to 9.87 during the second. Compare implementations within a batch size. The orders vary in size, and the batches ran under different load.

Each time is in milliseconds for the whole process. Orders per second uses all successful samples. Native means the reusable build loaded by the same PHP CLI as its stock counterpart. The standalone embeds its own PHP and OPcache runtime and uses its verified cache for this table.

| Orders | Implementation | p50 ms | p95 ms | Max ms | Orders/s |
|---:|---|---:|---:|---:|---:|
| 1 | Plain PHP | 57.06 | 63.15 | 63.43 | 17 |
| 1 | Plain + native | 58.02 | 65.26 | 73.88 | 17 |
| 1 | Tracing JIT | 60.59 | 66.62 | 67.81 | 16 |
| 1 | JIT + native | 62.41 | 70.30 | 72.50 | 16 |
| 1 | Standalone | 56.81 | 64.37 | 65.18 | 17 |
| 1,000 | Plain PHP | 63.53 | 67.68 | 73.98 | 15,512 |
| 1,000 | Plain + native | 65.21 | 69.15 | 84.51 | 15,025 |
| 1,000 | Tracing JIT | 67.19 | 68.20 | 69.89 | 14,939 |
| 1,000 | JIT + native | 68.15 | 72.71 | 75.95 | 14,446 |
| 1,000 | Standalone | 62.42 | 66.11 | 68.88 | 15,965 |
| 10,000 | Plain PHP | 136.23 | 142.95 | 150.85 | 72,978 |
| 10,000 | Plain + native | 130.39 | 134.75 | 144.66 | 76,337 |
| 10,000 | Tracing JIT | 126.91 | 134.38 | 136.38 | 78,085 |
| 10,000 | JIT + native | 126.66 | 131.31 | 141.26 | 78,043 |
| 10,000 | Standalone | 121.83 | 127.50 | 130.54 | 81,578 |
| 50,000 | Plain PHP | 454.56 | 500.49 | 514.22 | 108,394 |
| 50,000 | Plain + native | 419.21 | 450.23 | 451.92 | 118,148 |
| 50,000 | Tracing JIT | 396.47 | 434.73 | 453.61 | 124,334 |
| 50,000 | JIT + native | 393.28 | 422.76 | 428.49 | 125,411 |
| 50,000 | Standalone | 389.96 | 428.62 | 433.82 | 125,876 |

One process amortizes startup over the stream. The 50,000-order input contained 1,062,438 item lines and 36.7 MB of JSON. The reusable build reduced plain PHP median time by 7.8% at this size. With tracing JIT enabled the difference was under 1%. Treat small differences as inconclusive. The standalone handled 125,876 orders per second, including all validation and I/O.

The executable was 49,469,920 bytes. First launches in separate empty temporary directories took 6.38, 5.19, 4.05 and 4.66 seconds for 1, 1,000, 10,000 and 50,000 orders respectively. Each includes extraction and the entire workload. One observation per size under varying load cannot establish a relationship between extraction cost and batch size.

## Historical stage timings before native JSON decoding

~~~sh
python3 benchmarks/checkout/stages.py > /tmp/checkout-stages.json
~~~

In the original run, [stages.py](stages.py) added monotonic clock reads to a temporary copy of the real CLI. It uses the same 10,000-order input, trace preflight, mode probes and output checks as the main benchmark. Both stock and native launch six fresh processes per mode, reversing launch order each round. The timer spans the stream loop only. Output includes JSON encoding and writing to the pipe. Other time includes reading, framing, object destruction, loop overhead and instrumentation. Clock calls perturb the measurement, especially for small stages. Use the uninstrumented process table above for wall time.

All 24 diagnostic runs passed. One-minute load went from 9.70 to 10.13. Cells are independent medians in milliseconds and may not add up exactly.

| Implementation | Decode | Validate | Price | Output | Other | Loop total |
|---|---:|---:|---:|---:|---:|---:|
| Plain PHP | 44.85 | 11.26 | 11.07 | 10.76 | 8.04 | 85.99 |
| Plain + native | 44.33 | 11.17 | 3.31 | 10.00 | 8.04 | 77.19 |
| Tracing JIT | 45.31 | 5.82 | 5.64 | 10.01 | 7.17 | 74.62 |
| JIT + native | 43.60 | 5.61 | 2.94 | 10.10 | 8.05 | 69.89 |

Decoding consumed about 57% of the plain native loop and 62% of the JIT native loop. Pricing used about 4% in each. For a separate [pricing-only comparison](README.md), the 64-item decoded cart took 2,744 ns plain versus 819 ns with native pricing, and 1,256 ns with tracing JIT versus 781 ns with native pricing. These figures come from an earlier run of that benchmark. Its page now shows a later run (2,910.75 vs 764.84 ns plain). That warm test reuses carts and excludes decoding and validation.

## Avoiding the intermediate array

The initial streaming implementation (`a8817e0`) copied each decoded object's quantity and unit price into a new array before calling the pricing function. The compiler now reads checked integer properties from the existing objects. To isolate that change, a separate local experiment used plain PHP with each version's reusable extension. Each input repeated the 16 carts from `carts(64)` 625 times in order, compactly encoded as 21,425,000 bytes for 10,000 orders. Each variant passed a trace preflight and 12 alternating timed launches. One-minute load went from 20.46 to 19.38.

| Reusable build | p50 ms | p95 / max ms | Orders/s |
|---|---:|---:|---:|
| Copy into arrays | 259.14 | 276.79 | 38,074 |
| Read decoded objects | 245.08 | 255.04 | 40,446 |

The observed median fell 5.4%. This experiment uses only large carts. Its times are separate from the mixed-size comparison.

As a streaming check, stock PHP and the reusable build each handled 250,000 copies of the 5,000-cent single-item order with `php -n -d memory_limit=8M`. All 11,250,000 input bytes and 5,250,000 output bytes were processed correctly. The PHP memory limit excludes the driver. Memory for one decoded record still depends on its structure.

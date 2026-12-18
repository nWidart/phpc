# Warm checkout calls

**Result:** With the original array rows, compiled pricing priced a 64-line cart in 764.84 ns vs 2910.75 ns for plain PHP, 3.81× faster. With tracing JIT the gain shrank to 1.61× (749.13 ns vs 1208.13 ns). For a single order, the standalone CLI and stock PHP were within 2%: 55.90 ms vs 56.72 ms.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, release compiler and fixture `b67a962`.\
**Status:** Historical: superseded by [JSON response encoding and output writes](output.md).

For full-process measurements with fresh JSON orders, see [end-to-end batches](batch.md).

From the repository root, use the [benchmark toolchain](../methodology.md)
with 64-bit PHP. Run on an idle machine and record the commit with the JSON.

~~~sh
python3 benchmarks/checkout/compare.py > /tmp/checkout.json
# Quick check of one mode
python3 benchmarks/checkout/compare.py --mode plain --rounds 1 --warmups 1 --samples 2
~~~

The default run compares stock PHP and a reusable release build under plain
PHP, OPcache without JIT and OPcache with tracing JIT. Select one with
`--mode plain`, `--mode opcache` or `--mode jit`.

The runner copies the two pricing functions from the [CLI](../../examples/checkout/README.md)
and replaces its input and output code with the same PHP driver for both
variants. Each batch cycles 625 times through 16 prebuilt carts of a given
size (1, 4, 16 or 64 lines). Unit prices, quantities and order discounts vary
deterministically. The timer includes PHP iteration, argument lookup,
10,000 calls to `checkout` and checksum addition. It excludes compilation,
startup, extension loading, fixture preparation, JSON, validation and I/O.
This measures repeated pricing of decoded carts in memory. It cannot predict CLI
latency or the cost of processing a stream of fresh orders.

For each mode and size, a separate traced batch must produce exactly one
`phpc_native_1 native` line per checkout in the build and silence on stock PHP.
The [warm runner](../run.py) verifies the cache and JIT flags, the script's
cache status and Python's expected checksum for every batch, including
warmups. JIT status establishes enablement only. Timing runs disable tracing.

The default run reverses launch order in the second of two rounds. Each process
discards three warmups and measures ten batches. Under `modes` → mode →
`rows` → line count → `stock` or `native`, divide batch percentiles in ns
by `calls_per_sample` for average ns per checkout within that batch.
`iterations_per_second` counts checkouts. With 20 batches, p99 equals max.

Check `failed` before using the results. A build error, unavailable requested
mode, failed preflight or failed sample makes the command exit nonzero.
A preflight error skips that pair. A timed process failure or timeout
(60 seconds) loses all its measured samples, counted in `failures` with
details in `errors`.

## Historical warm results with array rows

The original checkout copied fields into array rows. The current CLI and runner use decoded `stdClass` rows directly. For the original measurements use release compiler and fixture `b67a962`, macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS. All 480 measured samples passed, along with the trace and checksum preflights. One-minute load averages at the start and end were 13.06 and 14.18. Each cell shows p50 / p95 in nanoseconds per checkout, computed from 20 batch averages.

| Lines | Runtime | Stock PHP | Compiled pricing | p50 speedup |
|---:|---|---:|---:|---:|
| 1 | Plain | 91.12 / 96.76 | 47.95 / 54.98 | 1.90× |
| 1 | OPcache | 80.01 / 85.70 | 43.89 / 48.60 | 1.82× |
| 1 | Tracing JIT | 40.28 / 47.75 | 24.50 / 34.95 | 1.64× |
| 4 | Plain | 221.11 / 262.55 | 80.67 / 88.84 | 2.74× |
| 4 | OPcache | 186.30 / 193.97 | 79.54 / 86.39 | 2.34× |
| 4 | Tracing JIT | 81.77 / 94.10 | 55.60 / 64.30 | 1.47× |
| 16 | Plain | 728.77 / 753.77 | 210.38 / 240.06 | 3.46× |
| 16 | OPcache | 608.06 / 643.16 | 217.04 / 268.49 | 2.80× |
| 16 | Tracing JIT | 289.00 / 332.85 | 185.21 / 202.15 | 1.56× |
| 64 | Plain | 2910.75 / 2963.55 | 764.84 / 795.20 | 3.81× |
| 64 | OPcache | 2434.57 / 2485.19 | 754.50 / 780.15 | 3.23× |
| 64 | Tracing JIT | 1208.13 / 1235.74 | 749.13 / 787.83 | 1.61× |

The extension hashes each literal key once at module startup, then asks Zend to find it by name in each row. This works with extra fields and different key orders. Before that change (`f78c71f`), the same 64-line native calculation took 958 ns plain and 944 ns with tracing JIT at p50. With cached hashes it took 765 ns and 749 ns respectively. These were separate runs, so load can affect the difference.

The slowest measured 64-line batch took 29.76 ms for plain stock PHP and 8.44 ms for the tracing JIT configuration with compiled pricing. There were outliers on small carts too. One plain native one-line batch averaged 118 ns per order against a p50 of 48 ns. PHP still iterates the batch driver and the compiler still checks row types, individual field types and integer overflow.

## Complete CLI on macOS

Use a new output path and a trusted local build of the example.

~~~sh
cargo build --release --locked
target/release/phpc standalone examples/checkout/checkout.php target/my-checkout
python3 benchmarks/checkout/cli.py target/my-checkout > /tmp/checkout-cli.json
~~~

The [CLI runner](cli.py) sends a 64-line, 2,400-byte order through stdin, expects 440,051 cents, and checks stderr and exit status. It times a first standalone launch in an empty private temporary directory. It then verifies native dispatch and times 20 fresh processes per case with alternating launch order. These wall times include startup, runtime verification where applicable, JSON decoding, validation, pricing, output capture and shutdown. OS file caches may be warm.

See [native responses and buffered writes](output.md) for current measurements. Earlier comparisons covered [native JSON decoding](json.md) and [input and metadata](input.md).

In the earlier pricing-only run, the 49,453,408-byte executable took 2.67 seconds to extract and run on its first launch. With that cache available, 40 measured launches completed without failure. One-minute load went from 12.53 to 11.85.

| CLI | p50 ms | p95 ms | Max ms |
|---|---:|---:|---:|
| Stock PHP with `-n` | 56.72 | 68.37 | 76.83 |
| Standalone checkout | 55.90 | 58.43 | 59.70 |

Startup dominates this single-order workload. The two medians were within 2%. Treat that difference as inconclusive. The warm pricing figures above apply to repeated calculations within a process.

# Warm checkout calls

From the repository root, use the [benchmark toolchain](../README.md)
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
This measures repeated pricing of in-memory arrays. It cannot predict CLI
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

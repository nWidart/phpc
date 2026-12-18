# Escaped JSON keys and fallback costs

**Result:** For 50,000 checkout orders, keeping valid escaped keys on the native path gave the biggest gain. An escaped metadata key on each order took 90.89 ms at p50, down from 396.26 ms, and escaped list and field names took 116.47 ms, down from 378.50 ms. Literal fields were effectively unchanged, and late duplicates improved only 1.6% to 3.4%.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, CLI OPcache and JIT off. Builds `dc88e73` (previous) and `3696e66` (updated).\
**Status:** Historical: superseded by [Duplicate JSON keys and validation errors](duplicates.md).

The [reader](../../src/json.c) compares decoded characters with the schema as it validates the key. Literal keys still have an inlined byte comparison. Neither path allocates a decoded name. See [native dispatch](../../examples/checkout/README.md#native-dispatch) for examples and limits.

## When PHP still has to decode the input

A second discount at the end of an order makes the response helper decline after reading the items. The previous build then tried to parse the same bytes again in the native decoder before PHP ran the original body. The updated decoder recognizes the verified response caller, reports `phpc_native_2 replay` and returns control to PHP immediately. The original decoder runs once in Zend. The native pricing loop can still process the resulting objects.

With a duplicate on every order, p50 fell 3.4% and the updated build finished first in 19 of 20 paired rounds. With a duplicate every seventh order (7,142 misses), p50 fell 1.6%. These small differences warrant caution on a shared host. Avoiding the repeated attempt still leaves a full native scan followed by PHP decoding, object allocation and validation. These cases measure valid orders with late duplicates. They do not measure early syntax errors or exception handling.

## End-to-end results

The [runner](fallback.py) compared reusable builds from `dc88e73` and `3696e66` on macOS arm64 with 16 logical CPUs and PHP 8.4.29 NTS, with CLI OPcache and JIT off. Both used `--batch --buffered` and the same [mixed carts](batch.md). Wall time includes process startup, pipe setup, writes of up to 64 KiB, output capture and shutdown. Order generation and checking ran outside the timers. The one-minute load average changed from 16.16 to 11.69.

| Input | Build | p50 ms | p95 ms | Max ms | Orders/s |
|---|---|---:|---:|---:|---:|
| Literal fields | Previous | 88.89 | 93.01 | 110.62 | 553,230 |
| Literal fields | Updated | 89.08 | 91.62 | 91.91 | 561,949 |
| Escaped metadata | Previous | 396.26 | 454.62 | 455.36 | 122,750 |
| Escaped metadata | Updated | 90.89 | 98.82 | 99.12 | 546,136 |
| Escaped schema | Previous | 378.50 | 394.06 | 446.57 | 130,671 |
| Escaped schema | Updated | 116.47 | 121.68 | 124.03 | 426,002 |
| Duplicate every seventh | Previous | 136.36 | 147.69 | 156.07 | 361,838 |
| Duplicate every seventh | Updated | 134.12 | 146.34 | 149.05 | 368,792 |
| Duplicate every order | Previous | 396.13 | 407.54 | 416.60 | 125,382 |
| Duplicate every order | Updated | 382.52 | 391.22 | 414.91 | 129,817 |

Each case alternated launch order over 20 paired rounds. All 200 timed processes exited successfully with exact output and empty stderr. Separate untimed runs checked the complete dispatch sequence. Percentiles use nearest rank, so p95 is the second slowest and p99 equals the maximum. Throughput divides total orders by total elapsed time.

The metadata case spells `note` as `"\u006eote"` on each order. The schema case spells `items` as `"\u0069tems"` and every `unit_cents` as `"\u0075nit_cents"`. The duplicate cases append a different discount and calculate expected totals using the final value. Compare builds within each pair because the payload size and miss position differ across cases.

## Reproduce

From the repository root with the [benchmark toolchain](../methodology.md), use a fresh directory for both trusted builds. This leaves the working tree unchanged.

~~~sh
out=$(mktemp -d)
for rev in dc88e73 3696e66; do
    mkdir "$out/$rev"
    git archive "$rev" | tar -x -C "$out/$rev"
    (cd "$out/$rev" && cargo build --release --locked &&
        target/release/phpc build examples/checkout/checkout.php "$out/$rev-build")
done
python3 benchmarks/checkout/fallback.py "$out/dc88e73-build" "$out/3696e66-build" \
    --input bulk --orders 50000 --rounds 20 > "$out/results.json"
~~~

The report includes raw times, preflight errors and failure counts. Check `failed` before using the numbers. Use `--input file` for redirected stdin or `--input pipe` for the default subprocess writer.

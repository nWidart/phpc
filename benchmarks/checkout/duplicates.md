# Duplicate JSON keys and validation errors

**Result:** With a repeated discount on every one of 50,000 orders, p50 fell from 383 ms to 92 ms. With a duplicate every seventh order, p50 fell from 133 ms to 92 ms. Ordinary orders without duplicates got 3.5% slower, about 61 ns per order.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, plain PHP with OPcache and JIT disabled. Builds `a281459` (previous) and `7debecf` (updated).\
**Status:** Current.

The [reader](../../src/json.c) now prices the last value directly. The previous version fell back to PHP to decode the entire order, allocate objects and validate fields before calling native pricing.

**The tradeoff is visible on ordinary orders.** With no duplicates the updated build took 3.5% longer at p50 and was slower in 18 of 20 paired rounds. That is about 61 ns per order in this run. The updated reader must distinguish a replaceable type or range mismatch from a JSON error. Experiments changing whitespace checks did not consistently recover the difference. Genuine validation failures still pay for Zend decoding and exception handling. Their medians changed by less than 1%.

## Measurements

The [runner](fallback.py) compared reusable builds from `a281459` and `7debecf` on macOS arm64 with 16 logical CPUs and PHP 8.4.29 NTS. Both used plain PHP with OPcache and JIT disabled, `--batch --buffered` and the same [mixed carts](batch.md). Wall time includes process startup, pipe setup, writes up to 64 KiB, output capture and shutdown. Test data generation and checking ran outside the timers. The one-minute load average changed from 12.59 to 12.51.

| Input | Build | p50 ms | p95 ms | Max ms | Orders/s |
|---|---|---:|---:|---:|---:|
| No duplicates | Previous | 87.69 | 90.53 | 91.65 | 569,083 |
| No duplicates | Updated | 90.76 | 93.96 | 95.16 | 549,009 |
| Discount every seventh order | Previous | 133.40 | 143.90 | 144.91 | 370,536 |
| Discount every seventh order | Updated | 92.00 | 95.68 | 119.68 | 533,790 |
| Discount every order | Previous | 383.33 | 392.39 | 392.96 | 130,065 |
| Discount every order | Updated | 92.27 | 100.39 | 115.92 | 535,848 |
| Escaped quantity per row | Previous | 464.36 | 473.36 | 473.66 | 107,432 |
| Escaped quantity per row | Updated | 132.05 | 139.54 | 141.48 | 376,480 |
| Replaced item list | Previous | 371.89 | 378.65 | 386.87 | 134,217 |
| Replaced item list | Updated | 92.88 | 96.99 | 98.93 | 536,115 |
| Invalid first item | Previous | 344.92 | 353.99 | 363.39 | 144,462 |
| Invalid first item | Updated | 347.83 | 359.10 | 389.33 | 142,889 |
| Invalid final discount | Previous | 353.75 | 407.12 | 439.13 | 137,620 |
| Invalid final discount | Updated | 353.71 | 406.95 | 444.24 | 137,595 |

All 280 timed processes produced the exact expected bytes and exit status with empty stderr. The two invalid cases required exit 1 and checked the error message and line number on every record. Separate untimed runs checked the complete dispatch sequence. Each pair alternated launch order over 20 rounds. Times use nearest rank, so p95 is the second slowest observation and p99 equals the maximum. Throughput divides total orders by total elapsed time. The longest run took 444 ms on invalid final discounts.

## What each case measures

- The control keeps the original fields. The two discount cases append a different valid discount on 7,142 or 50,000 orders. Expected prices use the second discount.
- The row case adds `"quantit\u0079":"old"` before each literal quantity. The list case inserts `"items":[{}]` before the complete list. In each case, the original valid value comes last. Each updated order must emit only `phpc_native_3 native`.
- The first error case prepends an item with quantity zero. After detecting a bad row the reader can return early when there is no later array that could replace the list. The second error case appends `"discount_percent":-1` after the valid discount. Both builds must emit `phpc_native_3 fallback` then `phpc_native_2 replay` for every invalid order.

Input sizes and response lengths differ across cases. Compare builds within a pair. This measures a specific CLI workload on a shared host. It does not isolate parser time or measure standalone startup.

## Reproduce

From the repository root with the [benchmark toolchain](../methodology.md), build both revisions in a fresh directory.

~~~sh
out=$(mktemp -d)
for rev in a281459 7debecf; do
    mkdir "$out/$rev"
    git archive "$rev" | tar -x -C "$out/$rev"
    (cd "$out/$rev" && cargo build --release --locked &&
        target/release/phpc build examples/checkout/checkout.php "$out/$rev-build")
done
python3 benchmarks/checkout/fallback.py "$out/a281459-build" "$out/7debecf-build" \
    --duplicates --input bulk --orders 50000 --rounds 20 > "$out/results.json"
~~~

Check `failed` before using the report. Omitting `--duplicates` selects the [earlier replay comparison](fallback.md), which requires different builds.

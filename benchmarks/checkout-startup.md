# Checkout with parallel runtime extraction

**Result:** With an empty extraction directory, median checkout time fell from 2,003.45 to 1,824.82 ms. Reused launches were flat and the batch median rose from 99.04 to 100.78 ms. Child process variability limits attribution.

**Setup:** 16-core Apple M3 Max, Darwin 27.2 arm64, PHP 8.4.29, FrankenPHP 1.14.2, previous launcher `2f650aa`, 12 rotated rounds. The original run date and exact candidate revision were not recorded.

**Status:** Historical. These figures describe the original experiment. The recovered code has only been checked for correctness.

The embedded build with automatic extension selection occupied 5.19 MiB. See the [later checkout comparison](rerun-2026-12-18.md#checkout-cli-against-frankenphp) for a separate run.

After an untimed check, the driver rotated through 12 rounds per row. One-minute load fell from 26 to 20. The previous
launcher was built at 2f650aa. All 168 timed invocations passed the output
and exit checks. Values are milliseconds. At 12 samples nearest-rank p95
equals the maximum. Empty refers to the extraction directory, with OS caches
left warm after the untimed check.

| Build | Empty median | Empty p95 | Reused median | Batch median |
|---|---:|---:|---:|---:|
| Previous launcher | 2003.45 | 2176.57 | 56.54 | 99.04 |
| Parallel launcher | 1824.82 | 2102.90 | 56.62 | 100.78 |
| Embedded, auto extensions | 5.84 | 6.97 | 6.09 | 51.85 |
| FrankenPHP | 30.47 | 35.03 | 29.80 | 256.35 |

In 10 separate alternating empty-directory runs per launcher with
`PHPC_STARTUP_TRACE=1`, median runtime preparation fell from 86.59 to
56.06 ms. Child process time varied from a median of 1946 to 1804 ms.
The extraction change only directly targets preparation. Host variability
makes the overall speedup less certain. Embedded checkout avoids both
extraction and child process startup.

After the [checkout builds](frankenphp.md), set `PHPC_EMBED_RUNTIME` following the
[toolchain guide](../website/src/content/docs/guides/toolchain.md). Supply the old executable with
`--previous` or omit that option for a three-way comparison.

~~~sh
target/release/phpc standalone --embedded --auto-extensions examples/checkout/checkout.php "$out/linked"
python3 benchmarks/frankenphp.py "$out/hybrid" \
  "$out/frankenphp-1.14.2/dist/frankenphp-mac-arm64" \
  --embedded "$out/linked" --previous /path/to/previous-checkout --rounds 12
~~~

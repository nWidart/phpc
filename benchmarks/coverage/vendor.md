# Where Composer dependencies spend time

**Result:** Composer's include closure had the highest median self time in all four CLI workloads. With 64 PHP-Parser runs per process, parsing and token-map construction accounted for 2,339 and 1,768 µs of self time respectively. Neither method qualified for compilation at `4d5c7a6`. The observer increased median process time from 64.91 to 76.01 ms in this case.

**Setup:** On 2026-12-18 we ran the [locked apps](apps/README.md) at `5d471cd` using the compiler from `4d5c7a6` on macOS 27.2.1 arm64, Apple M3 Max, 16 logical CPUs, PHP 8.4.29 NTS with `-n`, Monolog 3.14.0, PHP-Parser 5.10.0 and Guzzle PSR-7 3.7.0. No OPcache or JIT. One-minute load fell from 19.06 to 16.16.

**Status:** Historical compiler baseline. [PR #93](https://github.com/nWidart/phpc/pull/93) subsequently enabled native token-map construction. See the [follow-up indexing experiment](https://github.com/nWidart/phpc/pull/99) for application timings. No native wrappers ran in these measurements. Use this ranking to choose experiments. It cannot predict speedups from compiling methods.

## Startup and repeated work

Each cell with three values shows median / nearest-rank p95 / maximum across 20 fresh processes. The two self columns are instrumented microseconds per process. The include closure in Composer's ClassLoader.php at line 575 is part of the vendor total. It includes file loading and compilation. The last two columns measure process wall time in milliseconds from Python invocation through exit and output capture, including observer startup and reporting where enabled.

| App | Repetitions | Vendor calls | Vendor self µs | Include self µs | Stock ms | With observer ms |
|---|---:|---:|---:|---:|---:|---:|
| monolog | 1 | 202 | 2058.87 / 2439.83 / 2756.88 | 1407.60 / 1601.38 / 1833.50 | 52.82 / 56.34 / 57.67 | 54.79 / 58.99 / 94.30 |
| monolog | 64 | 7006 | 2828.87 / 3233.69 / 3414.37 | 1397.21 / 1733.12 / 1754.63 | 54.04 / 58.26 / 60.75 | 57.28 / 61.37 / 61.85 |
| php-parser | 1 | 692 | 5361.77 / 5717.32 / 6397.74 | 4602.98 / 4841.26 / 5496.58 | 56.29 / 60.14 / 61.14 | 59.04 / 62.25 / 63.13 |
| php-parser | 64 | 34775 | 12641.73 / 13394.80 / 13603.54 | 4686.35 / 5151.41 / 5704.09 | 64.91 / 69.79 / 82.96 | 76.01 / 79.31 / 80.09 |
| psr7 | 1 | 291 | 2844.31 / 3276.47 / 4374.53 | 2053.75 / 2266.16 / 3233.54 | 56.78 / 60.95 / 74.92 | 57.91 / 63.45 / 73.15 |
| psr7 | 64 | 12702 | 3962.99 / 4239.22 / 4644.95 | 1947.02 / 2199.66 / 2322.29 | 57.13 / 60.32 / 60.78 | 63.00 / 66.51 / 67.47 |
| targets | 1 | 266 | 2473.67 / 2857.45 / 3249.29 | 1657.40 / 2044.38 / 2149.38 | 57.51 / 63.12 / 72.33 | 59.25 / 74.54 / 84.10 |
| targets | 64 | 12866 | 3626.18 / 3947.32 / 3971.20 | 1583.06 / 1843.71 / 1891.33 | 57.01 / 59.61 / 62.51 | 61.22 / 69.69 / 72.53 |

Each batch loads Composer once, then repeats the top-level fixture work 64 times. This includes the first iteration, object construction and output. Autoloading is still visible. For PHP-Parser the median include cost stayed near 4.6 ms while the median vendor total rose from 5.36 to 12.64 ms. This suggests studying module loading separately from parsing. These CLI programs use source files, so the results tell us little about the embedded VM loader.

## Methods with loop evidence

These are the two highest median self times per batch among package functions called at least ten times with a loop marker. Composer's own loader is excluded. Both time columns are in µs per batch, including all invocations. Inclusive intervals overlap across nested calls and recursion.

| App | Method | Calls | Self | Inclusive |
|---|---|---:|---:|---:|
| monolog | `LineFormatter::parseFormat` | 64 | 90.17 / 94.09 / 97.25 | 103.25 / 108.76 / 110.16 |
| monolog | `PsrLogMessageProcessor::__invoke` | 128 | 83.00 / 90.42 / 91.17 | 144.29 / 152.30 / 156.29 |
| php-parser | `ParserAbstract::doParse` | 64 | 2339.07 / 2430.76 / 3083.15 | 4150.45 / 4416.01 / 4790.82 |
| php-parser | `ParserAbstract::createTokenMap` | 64 | 1767.58 / 1811.42 / 1924.46 | 1767.58 / 1811.42 / 1924.46 |
| psr7 | `MessageParser::parseMessage` | 64 | 177.62 / 189.75 / 193.12 | 274.62 / 289.04 / 376.29 |
| psr7 | `Message::toString` | 64 | 41.69 / 46.70 / 56.09 | 172.51 / 191.77 / 233.71 |
| targets | `MessageParser::parseMessage` | 192 | 254.40 / 272.54 / 287.62 | 352.63 / 382.83 / 450.54 |
| targets | `MessageParser::getSingleHostHeader` | 320 | 51.24 / 52.97 / 59.57 | 379.73 / 491.70 / 523.08 |

The [observer](vendor_time.c) tracks synchronous user functions, methods and closures. It pauses a parent while accounting for a child. Self time includes internal functions, includes, scheduling stalls and some Zend instrumentation overhead. Top-level code outside observed calls contributes only to process time. A foreach fetch or backward jump marks a possible loop, including a possible goto. This says nothing about trip counts. Generators, fiber switches, unbalanced frames and depth above 1,024 invalidate the trace.

## Which bodies could run natively?

The [driver](vendor.py) runs `phpc inspect` on each observed vendor file separately with `PHPC_INSPECT_SKIPS=1 PHPC_COST_MODEL=1`. It matches by file, line and qualified or unambiguous short name. This estimates single-file eligibility before any Composer linking. It does not activate vendor compilation. Closures with the same scope and line share a counter and stay unattributed. Unmatched and ambiguous definitions get separate labels.

Counting definitions separately for each app, 233 of 368 vendor rows had unsupported signatures, 67 were closures, 36 had unsupported headers, 29 had unsupported nesting and two had unsupported bodies. The remaining getter, `Response::getStatusCode`, was inline-only. No observed named entry survived this filter. Unsupported signatures accounted for 50,496 of 67,349 vendor calls in the batches.

All eight methods in the loop table failed the signature check. For example, `doParse` returns a nullable array, `createTokenMap` and `parseMessage` return arrays, and `parseFormat` returns void. The later token-map implementation also needed guarded property reads, live constants and sequential loops. The [grammar probe](check_token_map.php) checks both maps and parser recovery. Repeating inspection with a newer compiler can change the classifications above.

## Reproduce

Follow the [matrix setup](apps/README.md#run-the-matrix) and run from the repository root.

~~~sh
python3 -B benchmarks/coverage/test_vendor.py
python3 -B benchmarks/coverage/vendor.py --rounds 20 --repeat 64 > target/vendor.json
~~~

Each case alternates stock-first and instrumented-first pairs. There is no untimed in-process warmup. Untimed oracle and coverage runs can warm OS caches. All 320 timed processes matched the original stock output repeated the requested number of times, exited successfully and produced no unexpected diagnostics. Every timed call count matched the independent [coverage observer](observer.c). The [reported samples](vendor-samples.json) include raw timing arrays in round order and group counts as definition and call pairs. The full command also emits each definition's samples and loop flag.

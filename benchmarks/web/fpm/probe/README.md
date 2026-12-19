# Web loader clocks

Use this diagnostic probe with one worker and serial requests. It adds clocks
only to the timed executables. The [runner](../costs.py) builds plain controls
separately. Keep throughput measurements on the uninstrumented builds.

## What the interval includes

The [link wrapper](cc) inspects the undefined zlib references of
`embedded_cache.o` in the actual Linux SDK. Other archive members can use zlib
for unrelated work. Unknown, incomplete or mixed loader hook sets fail the
build. Only calls inside `zend_file_cache_script_load` in the worker count.

* **Hook 1** measures one complete `uncompress` call. Internal zlib calls have
  no separate hooks, even with static zlib. Temporary allocation before that
  call and the copy into the arena remain outside the interval.
* **Hook 2** starts immediately before `inflateInit_` and ends after
  `inflateEnd`. This includes the header and body calls, intervening header
  checks, arena allocation and cleanup. The two `inflate` calls increment a
  counter without starting more clocks.

Both intervals sit inside loader time. Subtract the interval once to compute
the remainder. The streaming interval includes work between zlib calls, so it
cannot isolate zlib CPU cost. Compare total loader time on matched builds
and report the hook and its boundaries alongside any breakdown.

## Span schema 2

The tmpfs mapping contains 8,192 rows of twelve native-endian unsigned
64-bit integers. Row zero contains version 2 followed by eleven zeros.
Each subsequent row represents one request. The JSON stream records
`span_schema: 2` in its metadata and saves measured rows in `spans`.

| Zero-based index | Meaning |
| --- | --- |
| 0–5 | Monotonic nanoseconds at send, decode, reply, headers, completion callback and end |
| 6 | Total loader nanoseconds across modules in the request |
| 7 | Total nested decompression nanoseconds across modules |
| 8 | Loader returns |
| 9 | Completed decompression intervals, one per compressed module |
| 10 | Direct `inflate` calls, two per streamed module and zero for hook 1 |
| 11 | Loader hook, 1 or 2. Zero marks a missing hook or incomplete sample |

A quote loads two modules. Every other route loads one. Compressed controls
must inflate every module and record positive elapsed work. Raw controls
must record zero intervals, chunks and decompression time. A bailout can
skip the loader return. The worker marks the request invalid and starts the
next request with fresh state. The reader rejects missing rows, inconsistent
hooks, wrong counts, invalid nesting and mismatched client windows.

The [historical study](../../costs.md) used ten fields with no schema tag.
Its final count measured `uncompress` calls. The offline reader accepts these
as schema 1 only. Do not infer streaming work from a zero legacy count,
append new rows to that stream or pool breakdowns across schemas. Rerun
both sides under schema 2 for a matched loader comparison.

## Functional checks

Run from the repository root with Docker and Git history containing the
parent of the streaming change (`d109236`).

```sh
python3 benchmarks/web/fpm/probe/test_probe.py
python3 -m unittest discover -s benchmarks/web/fpm -p test_compare.py
python3 benchmarks/web/fpm/costs.py benchmarks/web/fpm/costs.jsonl.gz
```

The first command stages private copies of both loader splices and the
[bounded Zend fixture](../../../../tests/fixtures/embedded_loader.c) in an
isolated Linux container. It links plain and instrumented executables against
real zlib, compares output and corruption diagnostics, checks subsequent
requests and removes a hook to exercise link rejection. The fixture supplies
worker events only. Synthetic rows test supervisor alignment. These checks
do not run a PHP server or a timing campaign. The final command reads the
existing report offline.

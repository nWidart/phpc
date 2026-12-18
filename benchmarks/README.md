# Benchmarks

This directory holds every phpc benchmark: the runners, the fixtures and the measured results. Each page opens with its result, its setup and its status.

The reports use a 16-core Apple M3 Max (macOS arm64) with PHP 8.4.29 NTS unless otherwise noted. The machine was often busy, and each page records its load. Compare numbers only within one page. Separate runs of the same workload can differ by more than the effect being measured.

The [same-class method comparison](coverage/method-calls.md) measures direct getters, two line calculations and loops from zero to 128 iterations.

## Where phpc stands

| Workload | Result | Page |
|---|---|---|
| Integer loop compiled as a whole | 0.546 ns vs 20.44 ns per iteration in plain PHP (37×). With tracing JIT, tied with hand-inlined PHP. | [loops](loops.md) |
| Loop over an empty order | Stock PHP wins: 16.47 ns vs 23.62 ns. Native wins from two lines per order. | [loops](loops.md#how-small-can-the-loop-be) |
| 150,000 JSON orders in one process | 126 ms, vs 248 ms for `php -n` and 324 ms for FrankenPHP. | [FrankenPHP](frankenphp.md) |
| One JSON order, runtime already unpacked | 69 ms, vs 66 ms for `php -n` and 37 ms for FrankenPHP. | [FrankenPHP](frankenphp.md) |
| First launch with the macOS launcher | 1.9 s, which includes unpacking the runtime. | [FrankenPHP](frankenphp.md) |
| Laravel request, warm, in process | 4,419 req/s with `--laravel-http`, vs 3,663 for stock PHP. Go and Rust peers run 8.3× and 12.6× faster. | [Laravel](laravel/README.md) |
| Laravel, 8 persistent workers | 30,832 to 32,650 req/s, vs 23,269 for stock PHP. | [worker pool](laravel/pool.md) |
| Laravel executable size | 39.5 MB, down from 135 MB. | [compact](compact.md) |

## Native code

| Page | Measures |
|---|---|
| [PHP-Parser startup and indexing](coverage/parser-app.md) | CLI startup and warm public-method indexing across 46 Guzzle files, with fresh and reused parsers. |
| [Scalar wrapper costs](coverage/scalar-calls.md) | Direct methods, string operations and arithmetic under two cost models on PHP 8.3 and 8.4. |
| [Keeping loops missed by training](composer-profile/loops.md) | Warm two-rate quotes recovered to default speed. Cold results were mixed. |
| [Held-out Composer call profiles (historical)](composer-profile/README.md) | Training on one shipping route slowed two-rate quotes by 10.4% versus default. Includes four locked controls. |
| [Cross-class static calls](coverage/static-calls.md) | Live binding checks, short-loop cutoff and repeated pricing calls. |
| [Free-function wrappers](coverage/free-calls.md) | Direct arithmetic, inlined helpers and the cost of entering native code. |
| [Whole-loop results](loops.md) | Loops compiled as one native call, loop size crossover, CLI startup. |
| [Integer reductions](../docs/integer-reductions.md#measure-warm-execution) | Native loops over prebuilt PHP arrays and a late fallback to PHP. |

## Checkout and JSON

| Page | Measures |
|---|---|
| [Output](checkout/output.md) | Native JSON response and buffered output: 117 ms vs 578 ms for plain PHP. |
| [Duplicate keys](checkout/duplicates.md) | Orders with repeated JSON keys: 383 ms to 92 ms. Ordinary orders 3.5% slower. |

## Startup and packaging

| Page | Measures |
|---|---|
| [Compact archives](compact.md) | Executable size, cache verification and cached launch time for Symfony and Laravel. |
| [Embedded runtime](../docs/embedded.md#earlier-fixed-profile-macos-startup-measurement) | Single executable vs the extracting launcher: 35 ms vs 108 ms per Laravel request. |

## Comparisons with other runtimes

| Page | Measures |
|---|---|
| [FrankenPHP](frankenphp.md) | Checkout CLI startup and batch throughput against FrankenPHP's embedded CLI. |
| [Go and Rust peers](laravel/go/pool.md) | The protocol the Go and Rust quote servers implement. No results. |

The [Laravel](laravel/README.md) and [worker pool](laravel/pool.md) pages also compare with Go and Rust.

## Laravel requests in one process

| Page | Measures |
|---|---|
| [Warm quote requests](laravel/README.md) | Baseline for `--laravel-di` and `--laravel-http`, with Go and Rust. |
| [Controller and session options](laravel/specializations.md) | `actions` and `session`: 4,461 to 4,770 req/s. |
| [Cookies and URL history](laravel/cookies.md) | `cookies` and `history`. |
| [Transient services](laravel/transients.md) | `transients`: +9.6%, with a worse slowest termination. |
| [Lazy pipeline](laravel/pipeline.md) | `pipeline`: faster short circuits, no full-request gain. |
| [Route matching](laravel/routes.md) | `routes`: +11% on a 128-route table, slower on small tables. |
| [Transport](laravel/transport.md) | `wire` header helpers and two requests in flight. |
| [Laravel revisions](laravel/revisions.md) | Which Laravel source trees the options accept. |

## Laravel workers under load

| Page | Measures |
|---|---|
| [Worker pool](laravel/pool.md) | 1 to 16 persistent workers vs stock PHP, Go and Rust. |
| [Worker lifecycle](laravel/lifecycle.md) | Concurrent startup, worker replacement, authenticated sessions. |
| [Session guards](laravel/guards.md) | `guards`: 7,390 to 15,375 req/s on 8 workers. |
| [Middleware factories](laravel/factories.md) | `factories`: repeated middleware construction. |
| [Injected middleware](laravel/injected.md) | `injected` and `gather`: higher throughput, worse p99. |
| [CORS and paced load](laravel/cors.md) | `cors` and fixed request rates. |
| [Admission](laravel/admission.md) | Session-aware placement, rejected requests, steady and burst traffic. |
| [Deadlines](laravel/deadlines.md) | Dispatch deadlines and shared file sessions. |
| [Lock contention](laravel/contention.md) | Session locks up to 16 KiB and per-request framework costs. |
| [Dispatch](laravel/dispatch.md) | `dispatch`: callable injection and URL matching. |

## Historical

These pages measure older builds. Each one names the page that replaces it.

| Page | Replaced by |
|---|---|
| [First wrappers baseline](results.md) | [loops](loops.md) |
| [Wrapper dispatch](dispatch/README.md) | [loops](loops.md) |
| [Symfony and Laravel, first standalone](frameworks.md) | [startup](startup.md), then [compact](compact.md) |
| [Standalone startup](startup.md) | [compact](compact.md) |
| [Checkout pricing](checkout/README.md) | [output](checkout/output.md) |
| [Checkout batch](checkout/batch.md) | [duplicates](checkout/duplicates.md) |
| [Native JSON input](checkout/json.md) | [input](checkout/input.md) |
| [Unused JSON fields](checkout/input.md) | [output](checkout/output.md) |
| [JSON fallback](checkout/fallback.md) | [duplicates](checkout/duplicates.md) |
| [Shared-memory sessions](laravel/memory.md) | [contention](laravel/contention.md) |

## Run benchmarks

- [Methodology](methodology.md) explains the default runner, what it times and how to read its JSON.
- Each page has its own reproduce section.
- [PR benchmarks](ci/README.md) compare compiler, harness and fixture changes with the PR base.

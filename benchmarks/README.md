# Benchmarks

This directory holds every phpc benchmark: the runners, the fixtures and the measured results. Each page opens with its result, its setup and its status.

The reports use a 16-core Apple M3 Max (macOS arm64) with PHP 8.4.29 NTS unless otherwise noted. The machine was often busy, and each page records its load. Compare numbers only within one page. Separate runs of the same workload can differ by more than the effect being measured.

The [same-class method comparison](coverage/method-calls.md) measures direct getters, two line calculations and loops from zero to 128 iterations.

## Where phpc stands

The [18 December re-run](rerun-2026-12-18.md) measured these rows at `b94f892` in one session, except where the Page column names another report. The linked pages hold earlier runs and their detailed experiments.

| Workload | Result | Page |
|---|---|---|
| Integer loop compiled as a whole | 0.568 ns vs 21.61 ns per iteration in plain PHP (38×). With tracing JIT, tied with hand-inlined PHP. | [re-run](rerun-2026-12-18.md#removing-calls-from-the-inner-loop) |
| One short native call | Regression: 20.57 ns vs 14.61 ns per warm call to `clamp()` in plain PHP, 5.19 vs 3.88 ns with tracing JIT. Ordinary PHP calls in a build cost the same as stock. Measured at `9cd82b1`. | [single call](single-call/2026-12-19.md) |
| Loop over an empty order | Stock PHP wins: 17.99 ns vs 25.45 ns. Native medians win from one line per order. | [re-run](rerun-2026-12-18.md#order-size) |
| Two one-line arrow functions per iteration | Regression: 2.98 ms vs 1.85 ms per warm batch for stock PHP. `PHPC_COST_MODEL=1` keeps them in Zend. | [re-run](rerun-2026-12-18.md#default-runner-and-dynamic-control) |
| 150,000 JSON orders in one process | 99 ms, vs 217 ms for `php -n` and 269 ms for FrankenPHP. | [re-run](rerun-2026-12-18.md#checkout-cli-against-frankenphp) |
| One JSON order, runtime already unpacked | 59 ms, vs 57 ms for `php -n` and 31 ms for FrankenPHP. | [re-run](rerun-2026-12-18.md#checkout-cli-against-frankenphp) |
| First launch with the macOS launcher | 1.9 to 2.2 s, which includes unpacking the runtime. | [re-run](rerun-2026-12-18.md#checkout-cli-against-frankenphp) |
| Laravel, Symfony and WordPress, one request per process | The packaged Composer VM starts Laravel faster than stock PHP: 55.06 vs 65.73 ms per cold `json` request. Symfony is still slower, 21.97 vs 20.45 ms. VM warm requests are 4.7 to 10.7% faster. `phpc build --composer` matched stock PHP. Measured at `788e293`. | [app baseline](app-baseline/2026-12-20.md) |
| Laravel request, warm, in process | 4,206 req/s with `--laravel-http`, vs 3,522 for stock PHP. Go and Rust peers run 8.8× and 12.6× faster. | [re-run](rerun-2026-12-18.md#laravel-in-one-process) |
| Laravel, 8 persistent workers | 35,175 req/s, vs 25,476 for stock PHP. | [re-run](rerun-2026-12-18.md#laravel-worker-pool) |
| Symfony, 8 persistent web workers against PHP-FPM | 18,393 vs 16,787 req/s for PHP-FPM with OPcache behind nginx, with lower p50 and p95. Fresh phpc processes served 1,149. Measured at `577f0a7`. | [workers](web/workers/2026-12-20.md) |
| Laravel executable size | 39.5 MB, down from 135 MB. Flat since `389c107`. | [compact](compact.md), [re-run](rerun-2026-12-18.md#compact-archives) |
| Web executable, 20,000-line page, one worker | 10,050 req/s vs 2,763 for `php -S` and 899 for FrankenPHP. Tied with `php -S` on a light page. | [web server](web/README.md) |

## Native code

| Page | Measures |
|---|---|
| [Single-call overhead](single-call/2026-12-19.md) | Cold process, first call and warm cost of one native hit, one guard fallback and one ordinary PHP call against stock PHP, with Homebrew and SDK PHP. |
| [Embedded CLI build cost](embedded-link.md) | Separate compiler and linker time across independent builds of three PHPTs. |
| [Native time in ten CLI fixtures](coverage/attribution/results.md) | Successful and failed handler time, remaining entry time and observer overhead under default and cost-model selection. |
| [Laravel HTTP under a binary size cap](web/module-budget.md) | Compare automatic and JSON-trained module selection with 4 MiB of headroom on JSON and Blade. |
| [Laravel HTTP with uncompressed hot modules](web/module-storage.md) | Compare default storage with a shared module trace under GCC CALL and HYBRID dispatch. |
| [Zend dispatch in the packaged web SDK](web/dispatch.md) | Matched CALL and HYBRID HTTP runs with Laravel JSON, Blade and a native compute control. |
| [Zend dispatch across Composer applications](coverage/dispatch-apps.md) | Matched CALL and HYBRID builds of Laravel, Symfony Console, Monolog and Guzzle PSR-7. |
| [Zend dispatch on Apple Silicon](coverage/zend-dispatch.md) | Matched GCC builds with CALL and HYBRID dispatch, including fresh and warm PHP-Parser indexing. |
| [PHP-Parser startup and indexing](coverage/parser-app.md) | CLI startup and warm public-method indexing across 46 Guzzle files, with fresh and reused parsers. |
| [Scalar wrapper costs](coverage/scalar-calls.md) | Direct methods, string operations and arithmetic under two cost models on PHP 8.3 and 8.4. |
| [First and repeat vendor calls](coverage/vendor-profiles.md) | Historical stock PHP profiles after Composer bootstrap. |
| [Composer vendor execution](coverage/vendor.md) | Method self time, possible loops and compilation blockers in four locked CLI programs. |
| [Keeping loops missed by training](composer-profile/loops.md) | Warm two-rate quotes recovered to default speed. Cold results were mixed. |
| [Held-out Composer call profiles (historical)](composer-profile/README.md) | Training on one shipping route slowed two-rate quotes by 10.4% versus default. Includes four locked controls. |
| [Cross-class static calls](coverage/static-calls.md) | Live binding checks, short-loop cutoff and repeated pricing calls. |
| [Linked function checks](bindings.md) | Historical cost of checking one to eight live bindings per call. |
| [Free-function wrappers](coverage/free-calls.md) | Direct arithmetic, inlined helpers and the cost of entering native code. |
| [Composer dispatch](coverage/composer-dispatch.md) | Historical application and vendor call coverage with stock call counts. |
| [Whole-loop results](loops.md) | Loops compiled as one native call, loop size crossover, CLI startup. |
| [Integer reductions](https://nwidart.github.io/phpc/explanation/integer-reductions/#measure-warm-execution) | Native loops over prebuilt PHP arrays and a late fallback to PHP. |

## Checkout and JSON

| Page | Measures |
|---|---|
| [Output](checkout/output.md) | Native JSON response and buffered output: 117 ms vs 578 ms for plain PHP. |
| [Duplicate keys](checkout/duplicates.md) | Orders with repeated JSON keys: 383 ms to 92 ms. Ordinary orders 3.5% slower. |

## Startup and packaging

| Page | Measures |
|---|---|
| [Composer VM cold start after cache seals](app-baseline/2026-12-20.md) | Cold processes and warm in-process requests under a moved `phpc build --composer` and the packaged Composer VM, after the launcher's cache seals. |
| [Laravel, Symfony and WordPress against stock PHP](app-baseline/2026-12-19.md) | Historical. The same harness before the cache seals, when the VM started 27 to 41% slower. |
| [Direct VM inflation at CLI startup](coverage/arena-loader.md) | Compare first launch, repeat latency and peak RSS for a large literal, Symfony Console and Laravel JSON with compressed and raw modules. |
| [Module loading and property reads](coverage/loading.md) | Historical CLI launches and isolated getter and loop costs. |
| [Module selection, startup and peak memory](coverage/module-startup.md) | Compare size-only, static and trained selection under matched caps in four Composer applications. |
| [First working web page](web/first-page.md) | Install, build, restart, edit, relocation and rollback for plain Composer and Laravel with the packaged CLI, Compose and Docker. |
| [Compact archives](compact.md) | Executable size, cache verification and cached launch time for Symfony and Laravel. |
| [Embedded runtime](https://nwidart.github.io/phpc/explanation/embedded-runtime/#earlier-fixed-profile-macos-startup-measurement) | Single executable vs the extracting launcher: 35 ms vs 108 ms per Laravel request. |

## Comparisons with other runtimes

| Page | Measures |
|---|---|
| [Checkout first launch](checkout-startup.md) | Historical parallel extraction and embedded checkout comparison. |
| [FrankenPHP](frankenphp.md) | Checkout CLI startup and batch throughput against FrankenPHP's embedded CLI. |
| [Bytecode loading and HTTP worker handoffs](web/costs.md) | Separate embedded image loading from worker communication and test raw modules and joined writes on mixed cart traffic. |
| [PHP-FPM and phpc behind Nginx](web/fpm.md) | Returning carts, native quotes and mixed success and error traffic through the same reverse proxy, including sustained CPU, memory and latency tails. |
| [Web server](web/README.md) | `phpc build --web` against `php -S` and FrankenPHP over loopback HTTP, 1 to 8 workers. |
| [Persistent web workers against PHP-FPM](web/workers/2026-12-20.md) | Fresh and persistent `phpc build --web` executables against PHP-FPM behind nginx, Symfony and Laravel, 1 and 8 workers. |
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

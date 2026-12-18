# PHP-Parser startup and indexing

**Result:** Indexing 46 files with one parser took 80.01 ms per standalone launch versus 114.34 ms with stock PHP. In a warm process the same index took 62.57 ms embedded versus 41.79 ms stock. Compiling the token map cut embedded parser construction from 63.60 to 28.44 µs. It helped when creating 46 parsers per pass (66.37 to 64.41 ms) and made little difference when reusing one. For long-running tools, the larger opportunity is the cost of executing ordinary PHP in the SDK.

**Setup:** On 2026-12-19 we ran the [indexer](parser_index.php) from `996c33b` with release compiler `4fcd06e` on a 16-core Apple M3 Max, macOS 27.2.1 arm64. Homebrew PHP and the SDK both used PHP 8.4.29 NTS. The [lockfile](apps/composer.lock) pins PHP-Parser 5.10.0 and Guzzle PSR-7 3.7.0. No application framework was involved. One-minute load fell from 37.84 to 16.89. This busy host makes small differences and isolated stalls hard to interpret.

**Status:** Current. All 864 timed processes and 36 untimed checks passed. These are measurements of one local CLI workload, with source inputs already collected. Server throughput and directory scanning are outside the experiment.

## Where the time went

- **Construction.** The native method builds the token map once per parser. Both native variants won all 24 warm construction pairs. The constructor also initializes grammar callbacks, a lexer and token filters. This measures the whole factory call.
- **Indexing.** With 46 constructions, the embedded native version won 23 of 24 warm pairs. The median paired reduction was 2.7%. With one shared parser, construction happens before the warm timer. The same comparison split 11 wins to 13 losses. Reusing the parser avoids almost all the work this change accelerates.
- **CLI.** The embedded native build beat stock in all 24 single-parser launches, but the embedded Zend control already took only 80.56 ms. The native method alone cannot explain the launch advantage. Even the SDK CLI running ordinary source took only 96.45 ms. Launching just to construct a parser regressed slightly with native code in the embedded pair, with six wins in 24.
- **Warm runtime.** The SDK CLI already took 68.42 ms per shared-parser index using ordinary files. The embedded Zend control improved on that at 62.86 ms but still trailed Homebrew. The gap exists without phpc's module loader or any generated helper. The reusable native build on Homebrew took 41.35 ms. The SDK CLI had the worst shared-parser batch at 184.24 ms per pass.

The binaries use different Zend opcode dispatchers. On this Mac, `otool -tv` showed `_zend_vm_kind` returning 4 (HYBRID) for Homebrew and 1 (CALL) for the SDK. These are the constants in each installation's `Zend/zend_vm_opcodes.h`. The SDK configure log rejected global register variables. Both builds had debugging and thread safety disabled. Dispatch here refers to Zend interpreting PHP opcodes and is separate from the phpc helper or a JIT.

A useful next experiment is to hold the compiler, architecture, PHP extensions and build flags fixed and vary Zend dispatch alone where supported. The two distributions here differ in other ways, including their extension sets, so these results cannot attribute the gap to dispatch alone.

## Fresh processes

Each cell gives p50 / nearest-rank p95 / maximum in milliseconds over 24 process launches. Construction includes startup and map validation. Both indexing cases include startup, input transfer, JSON decoding, parsing, the method search, output and process exit. The two indexing cases differ in parser lifetime. Building the executables and preparing input bytes are outside the timer.

| Runtime | Construct one parser | Index with 46 parsers | Index with one parser |
|---|---:|---:|---:|
| Stock PHP | 60.57 / 74.57 / 125.90 | 115.32 / 144.01 / 195.07 | 114.34 / 121.70 / 124.72 |
| SDK CLI | 16.64 / 18.60 / 20.22 | 99.02 / 115.44 / 117.42 | 96.45 / 108.67 / 111.00 |
| Reusable Zend | 62.17 / 75.18 / 110.29 | 116.99 / 132.46 / 133.51 | 116.66 / 128.74 / 165.03 |
| Reusable native | 62.14 / 71.75 / 73.74 | 116.10 / 137.19 / 196.63 | 115.97 / 135.21 / 141.18 |
| Embedded Zend | 10.90 / 12.41 / 12.70 | 84.25 / 96.35 / 152.99 | 80.56 / 87.70 / 108.87 |
| Embedded native | 11.12 / 13.29 / 13.56 | 81.51 / 95.19 / 102.62 | 80.01 / 89.22 / 98.19 |

## Warm execution

Each cell gives p50 / p95 / maximum of 24 batch averages. Construction times are **µs per parser**. Index times are **ms per 46-file pass**. Maxima describe slow batches and cannot identify the slowest individual call.

| Runtime | Construct (µs) | Index with 46 parsers (ms) | Index with one parser (ms) |
|---|---:|---:|---:|
| Stock PHP | 43.96 / 52.66 / 56.28 | 43.82 / 69.21 / 74.92 | 41.79 / 45.47 / 46.69 |
| SDK CLI | 59.73 / 66.52 / 69.15 | 71.28 / 74.08 / 74.63 | 68.42 / 82.67 / 184.24 |
| Reusable Zend | 43.09 / 46.35 / 46.63 | 43.90 / 50.64 / 75.99 | 41.47 / 44.07 / 51.09 |
| Reusable native | 26.59 / 30.32 / 30.71 | 42.60 / 46.68 / 57.18 | 41.35 / 42.80 / 43.95 |
| Embedded Zend | 63.60 / 73.17 / 89.12 | 66.37 / 69.20 / 76.69 | 62.86 / 67.24 / 144.95 |
| Embedded native | 28.44 / 32.33 / 34.82 | 64.41 / 67.62 / 68.65 | 62.57 / 67.83 / 70.04 |

## Effect of the native method

For each packaging mode, compare native with its own Zend control in the same round. Each cell shows the median percentage change in elapsed time and the number of faster native runs out of 24. Negative values mean less time. These ratios can differ from a ratio of the two medians above.

| Workload | Reusable | Embedded |
|---|---:|---:|
| Launch and construct | +0.1% · 12/24 | +3.0% · 6/24 |
| Launch and index with 46 parsers | -0.6% · 13/24 | -2.2% · 21/24 |
| Launch and index with one parser | -0.8% · 14/24 | -0.2% · 12/24 |
| Warm construction | -39.5% · 24/24 | -55.7% · 24/24 |
| Warm index with 46 parsers | -2.5% · 20/24 | -2.7% · 23/24 |
| Warm index with one parser | 0.0% · 12/24 | +0.5% · 11/24 |

## What ran

The [driver](parser_app.py) sends the same sorted sources over stdin to a [CLI indexer](parser_index.php). It parses every file under `guzzlehttp/psr7/src`, walks each syntax tree with `NodeFinder` and lists public methods by file ordinal, name and line. The input is PHP source data for the indexer. The embedded program itself ships as a binary.

The stock and SDK controls run the same script under `php -n` without a generated extension. Reusable builds use the installed PHP CLI with `-n` and only their generated extension. The two embedded builds each contain 500 compiled VM modules and 45 resources. They run after relocation with an empty `PATH` using the linked CLI and its in-memory OPcache file cache. No JIT, framework, profiler or training profile is active. The SDK CLI runs source with `-n` and helps distinguish the PHP build from the embedded loader.

Composer normally leaves vendor files to Zend. Each temporary app explicitly requires a byte-for-byte copy of the locked `ParserAbstract.php` in its root. Naming the copy `.inc` keeps it in Zend. Naming it `.php` makes it eligible for compilation. This controls selection without editing the class or enabling a separate vendor feature. Each control build must select zero native methods and each candidate must select only `ParserAbstract::createTokenMap()`.

- The driver rotates six workloads and six implementations in a balanced order. Each implementation occupies every position four times per workload. Runs are sequential. A fresh process still benefits from OS file caches.
- The warm constructor loop discards 20 warmups and measures 200 factory calls including cleanup. Map validation is outside the PHP timer. Warm indexing discards one complete pass and measures two more. Timing covers parsing, traversal, index assembly and equality checks. It excludes input decoding, the final digest and process startup. A shared parser is created once before warmup.
- Each workload and implementation gets a separate trace preflight. Warm construction expects 220 native calls, warm per-file parsing 138 and reuse one before timing. A one-pass CLI run expects 46 calls for per-file parsing and one for the other two cases. Controls must emit none. Timed runs disable tracing. Unexpected stderr, replay, timeout, nonzero exit, bad duration or differing output aborts the experiment.
- The constructor verifies a 175-entry token map. The ordered index must contain 331 methods across 46 files and match the pinned SHA-256. The [samples](parser-samples.json) include result digests, load readings, build plans, invocation order and all per-round durations in nanoseconds.

## Reproduce

Use the [embedded SDK](../../docs/embedded.md) with its CLI at `$PHPC_EMBED_RUNTIME/bin/php`, a matching PHP and `php-config` on PATH, Composer 2 and a populated Composer cache. From the repository root run

~~~sh
cargo build --release --locked
COMPOSER_DISABLE_NETWORK=1 composer install --working-dir=benchmarks/coverage/apps \
  --prefer-dist --no-dev --no-plugins --no-scripts --no-interaction
python3 -B benchmarks/coverage/test_parser_app.py
python3 -B benchmarks/coverage/parser_app.py --rounds 24 > target/parser-app.json
~~~

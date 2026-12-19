# Zend dispatch on Apple Silicon

**Result:** Enabling global registers and HYBRID dispatch cut warm PHP-Parser indexing from 58.40 to 38.49 ms per 46 files in matched GCC standalone builds. A fresh process went from 75.31 to 56.21 ms. Both comparisons used one parser and favored HYBRID in all 24 pairs. Stock PHP took 41.08 ms warm and 112.55 ms per launch. The new build closed the warm indexing gap on this workload. Launching just to create one parser showed no clear improvement.

**Setup:** On 2026-12-19 we ran the [driver](zend_dispatch.py) at `b2d40cc` with release compiler `ba07b62` on macOS 27.2.1 arm64, Apple M3 Max, 16 logical CPUs. All runtimes used PHP 8.4.29 NTS. The paired SDKs used GCC 16.2.0. The comparison builds used the existing Apple Clang 21.0.0 SDK and Homebrew PHP. The [lockfile](apps/composer.lock) pins PHP-Parser 5.10.0 and Guzzle PSR-7 3.7.0. No application framework was involved. One-minute load fell from 30.72 to 20.10. Treat small differences and individual stalls cautiously on this busy host.

**Status:** Current. All 864 timed processes and 36 untimed checks passed. This experiment leaves shipped SDK defaults unchanged. Test packaging, other applications and supported architectures before changing those defaults.

## Where the gain came from

- **Zend execution.** The GCC SDK CLI running source without phpc went from 63.09 to 41.30 ms warm with one parser. The median paired reduction was 34.2%, close to 34.1% for the embedded pair. The SDK CLI results show that the benefit extends to this workload without any native helper or embedded module loader.
- **Compiler choice.** Moving from Apple Clang CALL to GCC CALL reduced warm embedded time from 62.61 to 58.40 ms. Switching the GCC build to HYBRID saved a further 19.91 ms. The first comparison uses an earlier SDK build and is only context. With HYBRID the embedded version beat Homebrew by a paired median of 6.3%, with 24 wins.
- **Parser lifetime.** Creating a parser for each file still favored HYBRID. Warm embedded time fell from 59.69 to 40.42 ms, a paired median reduction of 31.8%. The shared-parser result is especially useful because the one native call happens before timing starts.
- **Costs.** Launching to construct one parser took 11.34 ms with GCC CALL and 11.19 ms with HYBRID, with only 13 wins. The HYBRID p95 rose from 11.99 to 12.36 ms and the worst launch from 12.04 to 12.52 ms. The standalone executable grew by 16,272 bytes over GCC CALL and 1,077,184 bytes over Clang CALL. The slowest fresh launch was a 119.15 ms stock launch with 46 parsers.

## Fresh processes

Cells show p50 / nearest-rank p95 / maximum in milliseconds over 24 launches. The index columns include process startup and all work through exit.

| Runtime | Construct one parser | Index with 46 parsers | Index with one parser |
|---|---:|---:|---:|
| GCC CLI CALL | 16.74 / 17.30 / 17.50 | 92.51 / 94.91 / 99.39 | 89.59 / 91.27 / 91.54 |
| GCC CLI HYBRID | 16.64 / 17.55 / 19.01 | 69.94 / 71.75 / 72.21 | 67.61 / 71.16 / 71.25 |
| GCC embedded CALL | 11.34 / 11.99 / 12.04 | 76.38 / 79.66 / 80.12 | 75.31 / 77.42 / 77.69 |
| GCC embedded HYBRID | 11.19 / 12.36 / 12.52 | 57.68 / 59.11 / 60.03 | 56.21 / 57.84 / 58.06 |
| Clang embedded CALL | 11.03 / 12.05 / 12.23 | 82.10 / 85.06 / 105.41 | 80.27 / 83.01 / 83.15 |
| Homebrew PHP | 60.56 / 63.44 / 65.14 | 116.75 / 118.75 / 119.15 | 112.55 / 116.45 / 116.87 |

## Warm execution

Cells show p50 / p95 / maximum of 24 process averages. Construction uses **µs per parser**. Indexing uses **ms per 46-file pass**. Maxima describe slow batches.

| Runtime | Construct one parser | Index with 46 parsers | Index with one parser |
|---|---:|---:|---:|
| GCC CLI CALL | 52.68 / 54.47 / 54.68 | 65.72 / 67.25 / 67.40 | 63.09 / 64.80 / 64.93 |
| GCC CLI HYBRID | 44.17 / 47.34 / 47.93 | 44.04 / 45.79 / 46.25 | 41.30 / 42.53 / 42.71 |
| GCC embedded CALL | 27.77 / 30.64 / 32.89 | 59.69 / 60.70 / 62.11 | 58.40 / 59.58 / 61.13 |
| GCC embedded HYBRID | 26.60 / 28.93 / 30.31 | 40.42 / 41.73 / 41.84 | 38.49 / 39.92 / 40.42 |
| Clang embedded CALL | 29.28 / 31.06 / 33.58 | 64.34 / 65.59 / 65.73 | 62.61 / 63.91 / 65.29 |
| Homebrew PHP | 43.75 / 46.71 / 46.97 | 43.85 / 45.92 / 46.95 | 41.08 / 42.92 / 42.96 |

## What changed

The [earlier indexing study](parser-app.md) found a gap between embedded and Homebrew PHP during repeated work. Those PHP distributions used different C compilers, extension sets and Zend dispatch modes. This experiment builds the same PHP release twice with GCC and changes one configure option.

- **GCC CALL** adds `--disable-gcc-global-regs`. The interpreter calls an opcode handler and returns to a dispatch loop.
- **GCC HYBRID** uses PHP's detected default. GCC can keep Zend's current frame and opcode pointers in registers x27 and x28 on this machine. The interpreter jumps between handlers. This comparison measures both changes together.
- **Context** comes from the Apple Clang SDK (CALL) and Homebrew PHP. Comparisons with these builds include other toolchain or packaging differences. Neither is the matched baseline.

The [driver](zend_dispatch.py) checks the GCC versions, configure commands apart from the prefix and switch, and loaded SDK module lists. The generated PHP configuration headers differed only in `HAVE_GCC_GLOBAL_REGS`. It rejects duplicate SDKs. On arm64, it checks that `zend_vm_kind()` returns 1 or 4 in each SDK CLI. The standalone linker strips this symbol, so the driver also checks the first indirect branch in `execute_ex` in the CLI and relocated binary (`blr` for CALL and `br` for HYBRID). These checks are specific to the measured code generation.

## Workload and checks

The [indexer](parser_index.php) reads the same 46 sorted PSR-7 source texts from stdin. It parses each file, walks its syntax tree and records public method names, file ordinals and line numbers. Source inputs are data for the indexer. Composer now autoloads the installed parser directly, so the harness removes the earlier fixture's explicit require of a local class copy. The two SDK CLIs and Homebrew run source under `php -n`. The three standalone executables use the embedded CLI, compiled Zend modules in memory and `PHPC_NATIVE_VENDOR=nikic/php-parser`. Only `ParserAbstract::createTokenMap()` is native. There is no JIT or training profile.

The [timing harness](parser_app.py) rotates six workloads and six implementations in balanced order. Each implementation occupies each position four times per workload. Runs are sequential.

- **Fresh CLI** covers spawning the process through collecting output and exit, including input transfer and JSON decoding. The OS file cache stays warm. Building the tools and reading the source files from disk are outside the timer.
- **Warm indexing** uses one untimed pass and averages two timed passes per process. The PHP timer covers parsing, traversal, index assembly and equality checks. It excludes process startup, decoding and the final digest. The single shared parser is constructed before warmup.
- **Warm construction** discards 20 warmups and averages 200 factory calls including cleanup. The timer excludes map validation.

Each case gets an untimed trace preflight. Warm construction expects 220 native calls, warm per-file parsing 138 and warm reuse one. The corresponding fresh CLI counts are 1, 46 and 1. Source controls expect none. Timed runs disable tracing. The harness stops on a wrong trace, replay, diagnostics, timeout, nonzero exit, invalid duration, inconsistent 175-entry token map or a mismatch in the 331-method index and its pinned digest. The [raw samples](zend-dispatch-samples.json) include execution order, load readings, binary hashes and paired statistics.

## Reproduce

Use the [embedded SDK prerequisites](https://nwidart.github.io/phpc/guides/executable/) on Apple Silicon with Xcode, Apple Clang, GNU GCC 16, PHP 8.4.29 NTS and Composer 2. Set `PHP_SRC` to a trusted php-src checkout containing `7d70f887545452179c543abf44c97d643498f62d`. Use fresh output directories and retain the configure logs. The GCC builds use the same compiler executable with the macOS SDK as sysroot. Both use the standard SDK flags including `-O2 -g0`. The generated helpers and final executable use the system `cc` in each case.

~~~sh
set -eu
cargo build --release --locked
COMPOSER_DISABLE_NETWORK=1 composer install --working-dir=benchmarks/coverage/apps \
  --prefer-dist --no-dev --no-plugins --no-scripts --no-interaction
export PHPC_JOBS=6
CC=clang python3 -B experiments/embedded/build.py "$PHP_SRC" target/clang
(
  CC=$(command -v gcc-16)
  export CC
  python3 -B experiments/embedded/build.py "$PHP_SRC" target/hybrid
  mkdir target/call
  git -C "$PHP_SRC" archive 7d70f887545452179c543abf44c97d643498f62d | tar xf - -C target/call
  (cd target/call && sh ../../experiments/embedded/configure.sh --disable-gcc-global-regs)
  PYTHONPATH=experiments/embedded python3 -B -c \
    'from build import finish, Path; finish(Path("target/call").resolve())'
)
python3 -B -m unittest discover -s benchmarks/coverage
for sdk in hybrid call; do
  export PHPC_EMBED_RUNTIME="$PWD/target/$sdk/install"
  python3 -B compatibility/phpt.py --embedded --jobs 3
  python3 -B compatibility/upstream/run.py --php-src "$PHP_SRC" --jobs 2 --phpc target/release/phpc
done
python3 -B benchmarks/coverage/zend_dispatch.py --clang target/clang/install \
  --call target/call/install --hybrid target/hybrid/install --rounds 24 > target/dispatch.json
~~~

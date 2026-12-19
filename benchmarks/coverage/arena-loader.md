# Direct VM inflation at CLI startup

**Result:** [Direct inflation](https://nwidart.github.io/phpc/explanation/embedded-arena/) reduced median peak RSS from 23.73 to 22.13 MiB when loading a compressed 1.75 MiB literal three times. The repeat went from 23.75 to 22.13 MiB. Symfony Console and Laravel JSON saved less than 0.2 MiB each. Launch time showed no reliable gain. On compressed Laravel, median time went from 41.55 to 41.29 ms and then from 43.03 to 43.04 ms. All three compressed cases had higher p95 latency in both blocks.

**Setup:** 2026-12-19, Apple M3 Max, 16 cores, 128 GiB, macOS 27.2.1 arm64. One release compiler at `f8b343a`, PHP 8.4.29 NTS, GCC HYBRID. Only the loader changed from `d109236` (parent) to `f8b343a` (direct). Six matched pairs, one first launch per executable, then two consecutive blocks of 40 pairs per case. One-minute host load ranged from 11.76 to 14.10.

**Status:** Current. All 972 plain launches and 12 separate trace checks passed. This measures whole CLI processes. The results do not predict HTTP throughput, persistent worker performance, Linux behavior or time inside the loader alone.

## What changed

The parent inflates a compressed module into temporary PHP memory, copies the body into the request arena and frees the temporary buffer. [#135](https://github.com/nWidart/phpc/pull/135) reads the header separately and inflates the body into the arena. The comparison includes its validation and error-handling changes. Both loaders still copy raw images. The raw controls help gauge differences when no decompression runs.

The clearest benefit came from the single large image. Its compressed variant used less peak RSS in all 80 repeat pairs. With raw storage the same probe used **more** memory with the new loader, by paired medians of 0.094 and 0.109 MiB. The raw framework controls also rose slightly. A process peak includes resident code, libraries and application data. It cannot isolate private allocation sizes or predict memory across workers.

## First launch

Each number is one observation after building, relocating, reading and verifying the executable, before any tracing or warmup. No OS cache flush. The parent ran first for compressed cases and second for raw cases. These first executions were much slower than repeats. The single samples and fixed order cannot establish a cold-start effect.

| Case | Parent ms | Direct ms | Parent MiB | Direct MiB |
|---|---:|---:|---:|---:|
| Literal, compressed | 335.94 | 310.38 | 23.69 | 22.11 |
| Literal, raw | 336.89 | 403.08 | 23.73 | 23.97 |
| Symfony, compressed | 312.81 | 437.54 | 22.23 | 22.22 |
| Symfony, raw | 361.09 | 384.59 | 24.34 | 24.38 |
| Laravel, compressed | 537.10 | 515.46 | 45.06 | 45.06 |
| Laravel, raw | 949.29 | 955.60 | 56.34 | 56.38 |

## Repeat launches

Each cell gives median / nearest-rank p95 / maximum in **ms**. The paired change is the median of `100 × (direct / parent − 1)` within each block. Positive means slower. The Faster column counts pairs in which direct finished sooner. A paired change can differ in sign from the difference between column medians.

| Case | Block | Parent | Direct | Paired change | Faster |
|---|---:|---:|---:|---:|---:|
| Literal, compressed | A | 17.49 / 19.21 / 21.39 | 17.46 / 19.78 / 20.40 | +0.88% | 18/40 |
| Literal, raw | A | 15.64 / 18.18 / 23.43 | 15.67 / 18.13 / 20.36 | -1.01% | 22/40 |
| Symfony, compressed | A | 18.70 / 20.31 / 20.39 | 18.82 / 21.12 / 21.92 | -0.10% | 21/40 |
| Symfony, raw | A | 16.02 / 17.96 / 20.35 | 16.07 / 18.77 / 19.37 | -0.24% | 21/40 |
| Laravel, compressed | A | 41.55 / 44.43 / 48.75 | 41.29 / 44.71 / 45.68 | -0.60% | 25/40 |
| Laravel, raw | A | 31.48 / 36.17 / 39.21 | 31.31 / 34.35 / 35.40 | -0.91% | 22/40 |
| Literal, compressed | B | 18.55 / 20.17 / 30.79 | 17.78 / 20.43 / 22.62 | -2.84% | 25/40 |
| Literal, raw | B | 16.61 / 18.82 / 20.91 | 16.38 / 19.29 / 19.79 | -1.43% | 23/40 |
| Symfony, compressed | B | 19.70 / 21.73 / 22.39 | 19.65 / 24.15 / 26.85 | +0.80% | 18/40 |
| Symfony, raw | B | 16.65 / 20.94 / 26.18 | 16.82 / 19.87 / 21.32 | -0.02% | 20/40 |
| Laravel, compressed | B | 43.03 / 46.00 / 46.40 | 43.04 / 47.48 / 54.52 | -0.08% | 21/40 |
| Laravel, raw | B | 31.72 / 34.87 / 38.40 | 31.85 / 35.71 / 36.54 | +1.63% | 15/40 |

The compressed literal's paired change reversed sign, as did Symfony's. Laravel's small median advantage in A disappeared in B. Its compressed worst stall in B grew from 46.40 to 54.52 ms. Symfony's compressed p95 rose from 21.73 to 24.15 ms in B. Treat these tails cautiously. Each p95 is the 38th of 40 sorted samples on a shared machine, and the raw controls moved too.

## Peak RSS on repeat launches

Median / p95 / maximum of child peaks in **MiB**. The paired difference is the median of direct minus parent in MiB. The Lower column counts pairs in which direct used less memory.

| Case | Block | Parent | Direct | Paired Δ MiB | Lower |
|---|---:|---:|---:|---:|---:|
| Literal, compressed | A | 23.73 / 23.91 / 23.92 | 22.13 / 22.23 / 22.28 | -1.578 | 40/40 |
| Literal, raw | A | 23.80 / 23.89 / 23.92 | 23.88 / 24.00 / 24.05 | +0.094 | 2/40 |
| Symfony, compressed | A | 22.27 / 22.39 / 22.39 | 22.16 / 22.30 / 22.33 | -0.125 | 40/40 |
| Symfony, raw | A | 24.33 / 24.42 / 24.52 | 24.34 / 24.47 / 24.55 | +0.023 | 13/40 |
| Laravel, compressed | A | 45.05 / 45.20 / 45.23 | 44.91 / 45.08 / 45.12 | -0.141 | 36/40 |
| Laravel, raw | A | 56.41 / 56.58 / 56.59 | 56.43 / 56.55 / 56.61 | +0.016 | 16/40 |
| Literal, compressed | B | 23.75 / 23.84 / 23.91 | 22.13 / 22.25 / 22.30 | -1.594 | 40/40 |
| Literal, raw | B | 23.83 / 23.92 / 23.94 | 23.92 / 24.05 / 24.08 | +0.109 | 4/40 |
| Symfony, compressed | B | 22.30 / 22.41 / 22.42 | 22.16 / 22.28 / 22.31 | -0.125 | 39/40 |
| Symfony, raw | B | 24.34 / 24.47 / 24.48 | 24.39 / 24.52 / 24.56 | +0.055 | 12/40 |
| Laravel, compressed | B | 45.14 / 45.23 / 45.27 | 44.98 / 45.08 / 45.11 | -0.172 | 38/40 |
| Laravel, raw | B | 56.43 / 56.59 / 56.61 | 56.47 / 56.58 / 56.59 | +0.047 | 14/40 |

## Fixtures and sizes

The [builder](arena_build.py) checks production package versions and references against the committed locks. It runs each source fixture with SDK PHP and `-n` before building.

- The isolated literal probe follows the [linked loader test](../../tests/embedded_loader.rs) with the default memory limit. It retains three results from requiring the same data module, then prints `1835008,1835008,1835008` at shutdown. Four VM loads include the entry.
- [Symfony Console](dispatch/symfony.php) and DependencyInjection 7.4.27 build a container and run one command. Output is `Subtotal: 3600`. The trace recorded 137 VM loads and one native call.
- [Laravel](../../examples/frameworks/laravel/request.php) 13.46.0 handles and terminates one synthetic JSON quote request in the CLI. Output is `{"currency":"EUR","total":3699}`. The trace recorded 488 VM loads and two native calls.

Module counts describe the packaged inventory. Payload bytes include VM images and resources. The last two columns give complete executable sizes in bytes. Direct added 48 bytes in every pair. Compression and `--raw-modules` are separate builds.

| Case | Modules | Payload | Parent | Direct |
|---|---:|---:|---:|---:|
| Literal, compressed | 2 | 2813 | 24666904 | 24666952 |
| Literal, raw | 2 | 1838120 | 26516248 | 26516296 |
| Symfony, compressed | 429 | 2607787 | 27358568 | 27358616 |
| Symfony, raw | 429 | 10025325 | 34838504 | 34838552 |
| Laravel, compressed | 6224 | 26498399 | 52060792 | 52060840 |
| Laravel, raw | 6224 | 97379635 | 123508216 | 123508264 |

## Matching and verification

- The [SDK preparation](arena_sdk.py) starts from one private `--web` HYBRID build of php-src `7d70f887545452179c543abf44c97d643498f62d` with GCC 16.2.0, `-O2 -g0 -ffp-contract=off`, NTS and JIT disabled. It retargets the Makefile and php-config in separate APFS copies before regenerating the adapter. Only `embedded_cache.o` is rebuilt and replaced. Of 1,836 archive members, only that object's bytes differed. Its SHA-256 starts with `b99a0cd9fb3073b6` for the parent and `77914ad79bb36fb3` for direct. A second preparation reproduced both objects byte for byte.
- Both links use the same release phpc built with Rust 1.99.0, the same PHP producer and headers, and the original private install's shared OPcache. SHA-256 prefixes were `2fc8534326010891` for phpc, `712dc633d77fda15` for PHP and `0c3be3056dcbb923` for OPcache. The [link wrapper](arena_cc.py) runs Apple Clang 21.0.0 twice with `-O2 -Wl,-dead_strip` on the same generated C, assembly and image table. Only the archive and output paths change.
- The [driver](arena_loader.py) verifies the Mach-O signatures, identical payload bytes within each pair, storage lengths for every VM image and the archive member supplying `zend_file_cache_script_load` in each link map. Disassembly of that function showed one `uncompress` call site in all six parent binaries and two `inflate` call sites in all six direct binaries. All dynamic libraries resolved under `/usr/lib`.
- The builder moves the binaries and deletes the build-time application copies. Each launch uses an empty working directory, private writable state and an empty PATH. The driver requires exact stdout, clean stderr, exit zero and positive measurements. One separate launch per binary sets `PHPC_VM_TRACE` and `PHPC_TRACE` after the first plain launch. Traces matched byte for byte across both loaders and storage modes per fixture. Each traced path was in the corresponding VM table. No trace timings enter the results.
- [Process measurement](process_rss.py) starts immediately before Python 3.15.3 calls `Popen` and stops on return from `wait4`. It includes startup, application work, output and shutdown. It excludes state and capture setup, verification and compilation. macOS reports child `ru_maxrss` in bytes. Every repeat launches a fresh process. Case order rotates each round, loader order alternates within each case and block B reverses A's starting order. No further warmups. One-minute load was 12.49–13.23 at first launch, 11.91–12.49 in A and 11.76–14.10 in B.
- During setup, compiler `99cd888` rejected Symfony's XML schema as a possible PHP tag. All measured binaries use the compiler at #135. Setup also required a relative module name and binary-safe reading of link maps. Those failed attempts ended before measurement. No timed failures, timeouts, retries or dropped samples.

## Reproduce

Use a full Git checkout with both loader commits, an APFS volume, Xcode and the [GCC HYBRID prerequisites](../web/dispatch.md#reproduce). Set `HYBRID` to the absolute path of that configured PHP build tree, one directory above `install`. Keep the original in place for the private producer's compiled extension path. Use the same GCC driver and sysroot. If using the wrapper in that guide, export `GCC16` and `SDKROOT` for the rebuild too. Use a fresh private directory without spaces or commas, PHP 8.4.29 and a populated Composer cache.

~~~sh
set -eu
umask 077
export CARGO_BUILD_JOBS=2 RUST_TEST_THREADS=2 COMPOSER_DISABLE_NETWORK=1
work=$(mktemp -d "$HOME/arena.XXXXXX")
mkdir "$work/compiler"
git archive f8b343a58f0f7f251c963e6241f2f258473d7178 | tar -xf - -C "$work/compiler"
(cd "$work/compiler" && cargo build --release --locked)
examples/frameworks/setup.sh "$work/apps"
python3 -B benchmarks/coverage/arena_sdk.py "$HYBRID" "$work"
python3 -B benchmarks/coverage/arena_build.py "$work" "$work/compiler/target/release/phpc" "$work/apps"
python3 -B benchmarks/coverage/arena_loader.py "$work" --rounds 40 > "$work/samples.jsonl"
~~~

Use newly linked executables for the first-launch observations. Keep the work directory private. The JSON lines preserve executable and payload hashes, ordered pairs of nanoseconds and peak RSS bytes, host load, timestamps, trace digests and load counts. Require the final `finished` record before summarizing. Group by phase and case, divide times by 1,000,000 and RSS by 1,048,576, then calculate the columns above before rounding.

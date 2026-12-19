# Zend dispatch in the packaged web SDK

**Result:** On four workers, changing GCC CALL to HYBRID raised median Laravel JSON throughput from 180.24 to 183.47 requests/s and Blade from 175.96 to 179.43. Across one and four workers, the median paired gains were 1.8–2.3%. The four-worker native compute control lost 5.5% in paired rounds. Keep the current release default while investigating the larger cost of booting Laravel for every request.

**Setup:** 19 December 2026, 08:47–08:53 CET. Apple M3 Max, 16 logical CPUs, macOS 27.2.1 arm64, PHP 8.4.29 NTS, Laravel 13.46.0. Local web SDK v0.1.0 archives built at `96f3d63`, runner `5c6821f`. One-minute load ranged from 17.2 to 37.4 at round boundaries. The host was busy.

**Status:** Current. All 108,000 timed HTTP requests passed. These are local package builds on the build Mac. No SDK was published. Linux, clean hosts and production traffic remain untested here.

## Throughput

Median requests/s over 12 rounds. The final columns compare HYBRID with GCC CALL within each round. The median of those ratios can differ from the ratio of the two medians.

| Workers | Response | Clang CALL | GCC CALL | GCC HYBRID | Paired change | Wins |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Laravel JSON | 47.50 | 48.31 | 49.17 | +2.3% | 10/12 |
| 1 | Laravel Blade | 47.03 | 47.49 | 48.37 | +2.0% | 12/12 |
| 1 | 20,000 lines | 15,060.87 | 14,998.34 | 15,071.81 | +0.1% | 6/12 |
| 4 | Laravel JSON | 178.13 | 180.24 | 183.47 | +1.8% | 12/12 |
| 4 | Laravel Blade | 174.32 | 175.96 | 179.43 | +2.0% | 11/12 |
| 4 | 20,000 lines | 22,727.22 | 24,203.45 | 23,102.37 | -5.5% | 4/12 |

HYBRID won 45 of 48 matched Laravel rounds. It also gained about 3% over the regular Clang build on each Laravel case. These small differences warrant repeating on a quiet host. The compute control was tied at one worker. At four workers it fell behind GCC CALL in eight rounds. These short batches are sensitive to scheduling. The data cannot attribute that loss to the dispatcher alone.

With two active clients per worker, median Laravel latency was around 40–46 ms. The two clients share a worker, so request latency includes queueing. The 4× worker increase delivered about 3.7× as many Laravel responses per second. It did little to reduce individual wait times.

## Latency

Pooled request times in milliseconds, nearest rank. One-worker JSON had a worse maximum with HYBRID despite a lower p95. Four-worker JSON had a lower maximum. HYBRID had slightly worse maximums on both Blade cases.

| Workers | Response | Build | p50 | p95 | p99 | Worst |
|---:|---|---|---:|---:|---:|---:|
| 1 | Laravel JSON | Clang CALL | 41.632 | 44.599 | 46.368 | 51.057 |
| 1 | Laravel JSON | GCC CALL | 41.142 | 43.777 | 44.775 | 47.510 |
| 1 | Laravel JSON | GCC HYBRID | 40.395 | 43.529 | 46.276 | 50.598 |
| 1 | Laravel Blade | Clang CALL | 42.254 | 44.770 | 46.677 | 56.529 |
| 1 | Laravel Blade | GCC CALL | 41.867 | 44.196 | 45.506 | 46.655 |
| 1 | Laravel Blade | GCC HYBRID | 41.009 | 43.556 | 44.953 | 47.313 |
| 1 | 20,000 lines | Clang CALL | 0.131 | 0.228 | 0.274 | 0.478 |
| 1 | 20,000 lines | GCC CALL | 0.131 | 0.142 | 0.194 | 4.644 |
| 1 | 20,000 lines | GCC HYBRID | 0.130 | 0.142 | 0.202 | 1.408 |
| 4 | Laravel JSON | Clang CALL | 44.695 | 45.924 | 48.053 | 81.561 |
| 4 | Laravel JSON | GCC CALL | 44.190 | 45.266 | 47.608 | 88.308 |
| 4 | Laravel JSON | GCC HYBRID | 43.402 | 44.602 | 46.010 | 69.733 |
| 4 | Laravel Blade | Clang CALL | 45.824 | 46.637 | 48.504 | 63.604 |
| 4 | Laravel Blade | GCC CALL | 45.345 | 46.549 | 50.990 | 60.294 |
| 4 | Laravel Blade | GCC HYBRID | 44.508 | 45.899 | 50.519 | 60.989 |
| 4 | 20,000 lines | Clang CALL | 0.332 | 0.455 | 0.796 | 40.583 |
| 4 | 20,000 lines | GCC CALL | 0.323 | 0.432 | 0.517 | 4.900 |
| 4 | 20,000 lines | GCC HYBRID | 0.331 | 0.450 | 0.517 | 7.668 |

## Packaging and execution

The [round data](dispatch-samples.json) includes individual wall times, run order, load readings, pooled percentiles and hashes. The optional JSON Lines output retains each request time. PHP uses `-O2 -g0` without JIT. The two GCC 16.2.0 builds differ in PHP's global register switch. Apple Clang 21.0.0 provides the ordinary macOS build. Both generated helper code and final application links use system `cc`. Rust 1.99.0 builds the compiler, server and client.

| Bytes | Clang CALL | GCC CALL | GCC HYBRID |
|---|---:|---:|---:|
| SDK archive | 26,259,133 | 26,871,848 | 26,891,589 |
| Laravel executable | 52,448,296 | 53,555,704 | 53,571,992 |
| Plain executable | 25,104,360 | 26,195,144 | 26,227,960 |

The [SDK smoke checks](../../experiments/embedded/smoke.py) passed for all three packages, including selected extensions, a missing MySQL socket, local curl, SQLite, native arithmetic and overflow replay. The relocated HYBRID SDK also passed all 31 bundled PHPT cases in run, VM and embedded modes against host PHP. The HTTP preflight loaded 466 compiled modules for JSON, 475 for Blade and one for the plain route. Those counts motivated a [separate storage control](module-storage.md).

## What ran

The [earlier Composer experiment](../coverage/dispatch-apps.md) reused a booted Laravel kernel. Here the Rust listener keeps its PHP worker processes alive, but each dynamic request starts a PHP request, loads compiled modules, boots the application and shuts the request down. A persistent process does not imply a persistent Laravel kernel. The warm HTTP measurements exclude SDK installation, linking, startup and the initial requests. See [first working page](first-page.md) for deployment timings.

- Laravel uses the [quote fixture](../../examples/frameworks/README.md), stock skeleton bootstrap and front controller, middleware, injected pricing service and controller. Two Accept headers select JSON and precompiled Blade at the same route. Each client arrives without cookies. Responses set two cookies. Sessions and cache use array drivers. The fixture has no external database, TLS or proxy.
- The [plain compute page](app/index.php) prices 20,000 lines in one native loop. This control keeps the listener and request lifecycle but leaves little PHP work for Zend. The [previous HTTP comparison](README.md) used a different client and included stock PHP and FrankenPHP. Its rates are separate observations.

### Validation

The [driver](dispatch.py) checks matching GCC versions, configure flags and generated headers, allowing the installation prefix and global-register change. It verifies each trusted local archive's SHA-256 sidecar and compares the static library, PHP producer object and module registry with the corresponding private export. The unpacked SDKs have identical PHP extension lists and byte-identical Rust compiler and server artifacts. Each relocated SDK builds both applications with its own compiler, the full extension profile and system tools on PATH. The Laravel build uses the trusted preparation step.

The driver checks macOS signatures and linked system libraries. Disassembly confirms VM kind 1 with an indirect call (`blr`) for both CALL producers and kind 4 with a branch (`br`) for HYBRID. It checks the first indirect transfer in `execute_ex` in each producer and all six linked applications. The GCC comparison includes the register change and its effect on dispatch. The Clang comparison also changes the C compiler and SDK header selection.

Stock PHP's built-in server checks the expected status, exact bodies, media types and Laravel cookie count. The driver removes its source, vendor and unpacked SDK copies before running the moved executables with empty PATH and private external state. Traces run separately from timing. All three builds must agree on every trace line. JSON and Blade invoke the same two native helpers, and only Blade loads the compiled view. The compute route calls one native helper.

### Timing

Each case starts three servers with the same worker count, queue capacity 64 and separate state. After one response check and ten warmups per client, only one server receives traffic at a time. Twelve rounds use all six orders twice. The [Rust client](dispatch_client.rs) starts two closed-loop threads per worker. Each thread sends 60 requests per round for Laravel and 180 for compute. A new TCP connection carries one HTTP/1.1 GET. Each response must have status 200, complete framing and the expected bytes. Errors, timeouts, missing samples or server diagnostics abort the comparison. No retries.

Wall time spans the first thread leaving the barrier through the last read, including validation between requests. Individual latency covers connect through clean EOF. The client runs on the same host as the servers. These results cover a fixed concurrency and include client and loopback costs. They do not establish maximum capacity or latency under independent arrivals.

## Reproduce

Use the [web SDK prerequisites](https://nwidart.github.io/phpc/guides/sdk/#reproduce-the-release-checks), Xcode, GCC 16, stock PHP 8.4.29 and a populated Composer cache on Apple Silicon. Set `PHP_SRC` to a trusted php-src checkout and `GCC16` to the absolute path of a working GCC 16 driver. Start with fresh directories. The GCC driver used here passes the same macOS SDK as `-isysroot` that `xcrun` reports to configure. Mixing Command Line Tools include paths with an Xcode sysroot caused an initial GCC build to fail at `__builtin_flt_rounds`. Both GCC exports were rebuilt from scratch with matching paths.

~~~sh
set -eu
mkdir -p target/sdk
export PHPC_JOBS=4
CC=clang python3 -B experiments/embedded/build.py --web "$PHP_SRC" target/sdk/clang
(
  export SDKROOT=/Applications/Xcode.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk
  test "$(xcrun --show-sdk-path)" = "$SDKROOT"
  printf '#!/bin/sh\nexec "$GCC16" -isysroot "$SDKROOT" "$@"\n' > target/sdk/gcc
  chmod +x target/sdk/gcc
  export GCC16 CC="$PWD/target/sdk/gcc"
  python3 -B experiments/embedded/build.py --web "$PHP_SRC" target/sdk/hybrid
  mkdir target/sdk/call
  git -C "$PHP_SRC" archive 7d70f887545452179c543abf44c97d643498f62d | tar xf - -C target/sdk/call
  (cd target/sdk/call && sh ../../../experiments/embedded/configure.sh \
    --with-curl --with-pdo-mysql=mysqlnd --disable-gcc-global-regs)
  PYTHONPATH=experiments/embedded python3 -B -c \
    'from build import finish, Path; finish(Path("target/sdk/call").resolve())'
)
for variant in clang call hybrid; do
  dir=target/sdk/$variant
  python3 -B experiments/embedded/package.py "$dir" "$dir/dist"
  python3 -B experiments/embedded/smoke.py "$dir/smoke" --build-from "$dir/dist"
  python3 -B experiments/embedded/smoke.py "$dir/smoke"
done
COMPOSER_DISABLE_NETWORK=1 examples/frameworks/setup.sh "$PWD/target/apps"
python3 -B -m unittest discover -s benchmarks/web
rustc --edition 2024 --test benchmarks/web/dispatch_client.rs -o target/test-client
target/test-client
python3 -B benchmarks/web/dispatch.py target/sdk target/apps/laravel \
  --raw target/requests.jsonl > target/dispatch.json
~~~

# Standalone startup with Symfony and Laravel

**Result:** With the Composer VM build, a cached Laravel JSON launch took 167.96 ms at the median, vs 357.30 ms for the previous standalone and 234.88 ms with four-worker checks. The cost is size and first-launch time: the Laravel executable grew from 79,689,472 to 135,021,536 bytes, and the first JSON launch took 1.48 s vs 0.79 s.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Symfony Console 7.4.27, Laravel Framework 13.46.0. Baseline executables from `cba4697`.\
**Status:** Historical: superseded by [Compact standalone archives](compact.md).

## Reproduce

Use the [macOS prerequisites](https://nwidart.github.io/phpc/guides/executable/#macos-launcher) and [fixture setup](../examples/frameworks/README.md). Provide a directory of trusted baseline executables named `console`, `artisan` and `http` from the [previous benchmark](frameworks.md) at `cba4697`. Keep the PHP toolchain and Composer locks identical. Set `COMPOSER_DISABLE_NETWORK=1` for cached installs.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
for mode in composer composer-vm; do
    mkdir "$out/$mode"
    target/release/phpc standalone "--$mode" "$out/projects/symfony/console.php" "$out/$mode/console"
    target/release/phpc standalone "--$mode" "$out/projects/laravel/artisan" "$out/$mode/artisan"
    target/release/phpc standalone "--$mode" "$out/projects/laravel/request.php" "$out/$mode/http"
done
mv "$out/projects" "$out/offline"
python3 benchmarks/startup.py path/to/baseline "$out/composer" "$out/composer-vm" \
    --rounds 20 --phase-rounds 12 > "$out/results.json"
~~~

The [runner](startup.py) installs a separate stock PHP reference and removes it before executing the standalone builds. It checks full stdout, stderr and exit status, supplies a random external key and uses separate temporary directories for each variant's caches and writable state. Each standalone runs from an unrelated directory with empty PATH. First launches also deny reads under Homebrew and /usr/local and check native traces. A separate VM preflight requires a trace from the relevant Symfony or Laravel Application class. Timing runs have tracing disabled. Check `failed` and `failures` before using the samples.

Each sample times an entire CLI process including shutdown and output capture. Variant order rotates and reverses between rounds. The OS file cache stays warm. JSON and Blade process one in-memory GET per launch. For throughput after boot, see the [warm request measurements](frameworks.md).

## Local results

PHP 8.4.29 NTS on macOS arm64, 16 logical CPUs, Symfony Console 7.4.27 and Laravel Framework 13.46.0. All **240 timed launches** passed, along with 12 first launches, four VM trace checks and 24 separate phase measurements. The one-minute load average fell from 30.89 to 19.53 during the timed comparison. Treat small differences cautiously.

Times in milliseconds are median / p95 / maximum for 20 launches. The median averages the middle pair and p95 is the second slowest. The previous build checked files sequentially. The updated source build uses up to four workers. The VM build also compiles eligible vendor modules and keeps a verified cache of requested bytecode.

| Workload | Previous source | Updated source | Composer VM | VM modules loaded |
|---|---:|---:|---:|---:|
| Symfony Console | 87.82 / 91.74 / 96.39 | 86.33 / 92.47 / 92.70 | 77.63 / 80.02 / 80.09 | 115 |
| Artisan list | 376.36 / 385.56 / 389.79 | 251.30 / 260.08 / 264.74 | 183.25 / 197.23 / 205.66 | 462 |
| Laravel JSON | 357.30 / 365.14 / 370.86 | 234.88 / 243.67 / 244.49 | 167.96 / 173.09 / 175.48 | 366 |
| Laravel Blade | 361.19 / 371.40 / 376.83 | 234.58 / 242.00 / 244.87 | 168.34 / 179.72 / 186.65 | 392 |

The module counts come from the single-request trace preflight with warmed application state. In separate relocated runs with 1,000 requests per process, JSON and Blade each completed with the expected final body and 2,000 native calls in service/controller order. Those runs loaded 382 and 394 VM modules respectively.

Cached JSON process time fell 34% with parallel checks and 53% with the VM build relative to the previous standalone. Both new builds still run the two native methods. These numbers include process overhead and provide no estimate of production HTTP throughput.

The compiler packaged 369 vendor files as Zend bytecode for Symfony and 4,818 for Laravel. On the JSON route, the verified module cache lets subsequent launches reuse the 366 requested modules without writing and deleting hundreds of files. A development build that staged the same VM archive in a fresh directory on every launch measured 234.31 ms at the median in an earlier 20-round run. That observation came from a separate run and is indicative only.

### Where time went

The optional `--phase-rounds 12` run uses `PHPC_STARTUP_TRACE=1` after the main comparison. Each cell gives the median duration of that phase in milliseconds. Phase medians need not sum to the separately measured wall time. The launcher timer excludes its own startup and final scratch cleanup.

| Cached JSON phase | Updated source | Composer VM |
|---|---:|---:|
| Prepare runtime and native extension | 10.47 | 10.57 |
| Verify application and prepare command | 122.77 | 75.97 |
| PHP child through exit | 94.11 | 73.78 |

Verification still accounts for nearly as much time as the PHP child. The smaller number of physical PHP files helps even though the archive and previously requested modules are both checked. The child timing includes bootstrap, autoloading, request work and shutdown. It does not isolate PHP parsing.

### First launch and size

Each variant had a separate empty temporary directory. First launches below are **single observations** in seconds with sandboxing and native tracing enabled. The console populated the runtime cache. Artisan and JSON each began with a new project cache. Blade then reused the JSON executable. OS file caches, signature checks and host load can affect these observations. The "Previous source" builds match [frameworks.md](frameworks.md), but this is a separate run, so its first launches differ from that page (3.77 s vs 7.80 s for the console). Compare first launches only within one table.

| First sandboxed launch | Previous source | Updated source | Composer VM |
|---|---:|---:|---:|
| Console | 3.77 | 2.47 | 2.56 |
| Artisan | 0.93 | 0.86 | 1.48 |
| JSON | 1.01 | 0.79 | 1.48 |
| Blade | 0.39 | 0.25 | 0.18 |

The Laravel executable grew from 79,689,472 bytes in the updated source build to 135,021,536 bytes with the VM archive. The console grew from 52,244,240 to 56,702,848 bytes. The cached improvement comes with a larger executable and more extraction work for a new Laravel project. A clean Mac remains untested.

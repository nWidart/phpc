# Compact standalone archives

**Result:** Compression cut the Laravel executable from 135.02 MB to 39.49 MB. A cached Laravel JSON launch took 132.38 ms at the median, down from 178.95 ms. Fresh Laravel extraction was slower in this sample: the first JSON launch took 1.16 s vs 0.81 s.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Symfony Console 7.4.27, Laravel Framework 13.46.0. Previous build from `db2b98c`. Busy host.\
**Status:** Current.

A [later re-run](rerun-2026-12-18.md) repeated the headline measurements on this page at `b94f892`.

## Reproduce

Use the [framework setup](../examples/frameworks/README.md) with the same macOS toolchain and Composer locks for both builds. Prepare two sets of trusted `--composer-vm` executables, one from `db2b98c` and one from the updated compiler. Each directory needs `console`, `artisan` and `http`. For each compiler, starting in its repository with a fresh output directory, run the following commands.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
mkdir "$out/apps"
target/release/phpc standalone --composer-vm "$out/projects/symfony/console.php" "$out/apps/console"
target/release/phpc standalone --composer-vm "$out/projects/laravel/artisan" "$out/apps/artisan"
target/release/phpc standalone --composer-vm "$out/projects/laravel/request.php" "$out/apps/http"
mv "$out/projects" "$out/offline"
echo "$out/apps"
~~~

Pass the two printed paths to the [runner](compact.py). Set `COMPOSER_DISABLE_NETWORK=1` for cached installs.

~~~sh
python3 benchmarks/compact.py path/to/previous/apps path/to/updated/apps \
    --rounds 20 --phase-rounds 12 > /tmp/compact.json
~~~

The runner installs a separate stock PHP reference and removes it before standalone checks. It compares all output, diagnostics and exit status with the expected values. First launches run under the macOS sandbox with Homebrew and /usr/local reads denied and verify native dispatch. VM preflights independently check the expected framework Application class. Timed runs use empty PATH, separate per-variant caches, external writable state and an unrelated working directory. Commands run in adjacent pairs, alternating which build goes first. OS caches stay warm. Check `failed` and `failures` before using the raw samples.

## Results on macOS arm64

PHP 8.4.29 NTS, Symfony Console 7.4.27, Laravel Framework 13.46.0 and 16 logical CPUs. All 160 timed launches, 96 separate instrumented launches, eight sandboxed first runs and eight VM trace checks passed. The host was busy. One-minute load averaged 39.94 at the start of timing, 35.86 after the wall-clock runs and 33.71 after phase timing. The updated build finished first in 79 of 80 matched pairs, including all 60 Laravel pairs.

### Size

Sizes use decimal MB. Cache totals count regular file lengths after running all three executables and both HTTP routes together. Filesystem allocation can differ.

| Artifact | Previous MB | Compact MB |
|---|---:|---:|
| Symfony Console executable | 56.70 | 19.01 |
| Laravel Artisan executable | 135.02 | 39.49 |
| Laravel HTTP executable | 135.02 | 39.48 |
| HTTP bytecode archive alone | 76.09 | 19.39 |
| Combined project caches | 176.82 | 59.13 |
| All extracted caches | 252.97 | 135.27 |

Runtime and application files are compressed individually in the executable. Extracted runtime files still occupy 48.61 MB. The archive stays compressed in the project cache. Lazily staged module files account for the same 27.38 MB on both builds. A separate check expanded all 4,818 records in the HTTP archive, verified lengths and OPcache headers, and matched all 417 staged records byte for byte after 1,000 JSON and 1,000 Blade requests. Each request made the expected two native calls.

### Cached process times

Milliseconds, median / p95 / maximum across 20 fresh processes. The median averages the middle two samples. P95 is the second slowest. These measurements include startup, one command or request, output capture and exit.

| Workload | Previous | Compact | VM loads, both builds |
|---|---:|---:|---:|
| Symfony Console | 78.10 / 94.92 / 101.13 | 69.30 / 81.57 / 85.07 | 115 |
| Artisan list | 194.31 / 223.57 / 226.38 | 144.64 / 154.36 / 164.25 | 462 |
| Laravel JSON | 178.95 / 194.21 / 203.97 | 132.38 / 144.04 / 165.94 | 366 |
| Laravel Blade | 179.36 / 195.51 / 221.86 | 133.26 / 153.02 / 198.70 | 392 |

### Preparation and verification

The launcher still checks the entire cache. It overlaps runtime, project and module checks and avoids inflating the bytecode archive on cache hits. The runner adds `runtime_us` and `application_us` within each instrumented sample to measure elapsed launcher preparation before the PHP child starts. This includes verification, lock acquisition, scratch setup and command assembly. It does not measure CPU time or just hashing.

| Workload | Previous preparation, ms | Compact preparation, ms | Previous PHP child, ms | Compact PHP child, ms |
|---|---:|---:|---:|---:|
| Symfony Console | 22.74 | 15.39 | 50.99 | 51.33 |
| Artisan list | 94.19 | 48.59 | 89.15 | 89.34 |
| Laravel JSON | 90.75 | 48.12 | 76.78 | 77.48 |
| Laravel Blade | 88.79 | 49.69 | 78.27 | 80.72 |

These are medians of 12 separate launches per case. For JSON, preparation fell 47% and the slowest preparation dropped from 107.46 to 53.10 ms. PHP child time barely changed. The runtime-ready interval alone increased from 10.50 to 14.48 ms while other verification proceeded concurrently. The comparison measures compression and scheduling together. It cannot attribute the improvement to either in isolation.

### First launch

Individual sandboxed runs in seconds, including native tracing, with one new temporary directory per variant. Console extracted the runtime. Artisan and JSON each began with an empty project cache. Blade reused the JSON cache.

| Workload | Previous | Compact |
|---|---:|---:|
| Symfony Console | 6.33 | 4.16 |
| Artisan list | 0.58 | 0.92 |
| Laravel JSON | 0.81 | 1.16 |
| Laravel Blade | 0.21 | 0.15 |

Fresh Laravel extraction was slower in this sample. A single run includes filesystem and signature-check variability. Repeated isolated cold starts on a clean Mac are still needed to characterize that cost.

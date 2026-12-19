# Symfony Console and Laravel performance

**Result:** Native arithmetic made no material difference to a warm Laravel JSON request: 271.71 µs vs 272.48 µs for stock PHP. In isolation the two native methods were slower, 44.60 ns vs 28.03 ns per pair. A cached standalone JSON process took 334 ms at the median vs 111 ms for stock PHP.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Composer 2.10.3, Symfony Console 7.4.27, Laravel Framework 13.46.0. Busy host.\
**Status:** Historical: superseded by [Standalone startup with Symfony and Laravel](startup.md).

Prioritize startup and larger units of work before expanding native coverage to more tiny methods.

## Reproduce

Run on macOS with the [framework prerequisites](../examples/frameworks/README.md), the [standalone toolchain](https://nwidart.github.io/phpc/guides/executable/#macos-launcher) and Python 3.9+. Choose a new output directory. Set `COMPOSER_DISABLE_NETWORK=1` for a fully cached install.

~~~sh
python3 benchmarks/frameworks.py target/framework-bin --rounds 20 --requests 200 > /tmp/frameworks.json
~~~

The [runner](frameworks.py) builds three executables and leaves them in the output directory. It creates private temporary projects, uses a random key supplied through the environment and isolates writable state by variant. A failure stops the run. Check `failed` before using the raw samples. The runner compares stdout, stderr and exit status, including a separate trace preflight for each executable. It measures the reusable build directly under PHP. The compiler itself runs only during preparation and the untimed `phpc run` compatibility check.

## Local results

PHP 8.4.29 NTS on macOS arm64 with 16 logical CPUs, Composer 2.10.3, Symfony Console 7.4.27 and Laravel Framework 13.46.0. All cases used `php -n` without OPcache or JIT. Each cell gives median / p95 / maximum in the row's unit. Each sample is a fresh process. For warm rows the measurement is the per-operation mean inside that process. The median averages the middle two samples and p95 is the second slowest of 20.

| Workload | Stock PHP | Reusable native build | Standalone |
|---|---:|---:|---:|
| Symfony command, ms | 73.91 / 76.38 / 77.06 | 76.05 / 83.13 / 83.37 | 85.27 / 89.20 / 90.45 |
| Artisan list, ms | 131.53 / 135.61 / 140.13 | 132.54 / 138.11 / 141.23 | 349.92 / 391.39 / 400.23 |
| JSON CLI, ms | 110.85 / 115.60 / 115.88 | 114.04 / 121.13 / 122.47 | 334.11 / 399.97 / 400.87 |
| Warm JSON request, µs | 272.48 / 279.51 / 281.67 | 271.71 / 279.88 / 293.66 | 275.78 / 283.88 / 290.12 |
| Blade CLI, ms | 111.38 / 119.65 / 124.46 | 112.96 / 119.12 / 119.79 | 334.28 / 342.75 / 359.45 |
| Warm Blade request, µs | 312.18 / 327.34 / 339.81 | 314.86 / 359.12 / 365.34 | 311.50 / 319.88 / 324.98 |
| Two arithmetic methods, ns | 28.03 / 28.82 / 29.84 | 44.60 / 45.16 / 45.31 | — |

All 400 timed launches passed. The host was busy. One-minute load averaged 33.94 at the start, 26.49 after host measurements and 19.45 at the end. Stock and reusable builds alternated order each round. The standalone ran separately after removing both the source and build directories. Small differences between variants are inconclusive. The slowest timed process took 401 ms.

- **Process time** includes startup, application work, output capture and shutdown. CLI runs handle one command or request. Runtime and framework caches are already populated. Symfony resolves the command with dependency injection. Artisan lists commands. Laravel handles an in-process GET through the HTTP kernel, middleware, controller and injected pricing service. No network, database or production server is involved.
- **Warm request time** uses PHP's monotonic clock after a complete first request. It includes creating each of 200 requests, handling, termination and a status check. The process prints its final body. A reusable kernel here measures this fixture only. It does not demonstrate safe long-running workers for arbitrary applications.
- **Dispatch time** measures one million iterations of the pricing and adjustment calls and checksum accumulation without HTTP or container resolution. The hybrid trace confirms two helpers. Method lookup and argument binding still occur in PHP. The standalone exposes only its selected entry point, so this separate probe uses the host builds.

## Relocation and first launch

After removing the installations and vendor trees, the runner launches each moved executable from another directory with an empty PATH. On the first pass the macOS sandbox also denies reads under Homebrew and /usr/local. All four outputs matched stock PHP, including the complete Artisan list, JSON and Blade. Later timed launches also use an empty PATH. This is local isolation evidence. A clean host is still unverified.

The first sandboxed console launch took 7.80 s with a fresh runtime cache. Artisan and JSON took 1.37 s and 1.38 s respectively with the runtime already available but separate new project caches. Blade then reused the JSON executable's cache and took 359 ms. These are individual observations including sandbox startup, extraction and framework initialization. A later run of the same builds in [startup.md](startup.md) measured 3.77 s, 0.93 s and 1.01 s, so treat single first launches as rough. The console binary was 52,244,016 bytes and each Laravel binary was 79,653,936 bytes.

The standalone verifies the embedded project against thousands of physical files at each launch. This extra work is a candidate for optimization. The timings above do not isolate verification from PHP startup or filesystem effects.

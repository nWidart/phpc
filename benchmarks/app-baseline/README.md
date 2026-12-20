# Application baseline: Laravel, Symfony and WordPress against stock PHP

This page describes a benchmark harness, not a report. Each measured run is a separate dated report:

- [20 December 2026](2026-12-20.md): after the launcher's cache seals, the packaged VM started Laravel 16.1 to 17.2% faster than stock PHP and Symfony 7.4 to 11.0% slower. A moved build matched stock PHP.
- [19 December 2026](2026-12-19.md), historical: a moved build ran within the noise of stock PHP. The packaged VM started 27 to 41% slower and served warm requests 3.9 to 7.9% faster.

Run it on macOS or Linux with Python 3.9+, the [embedded SDK](https://nwidart.github.io/phpc/guides/toolchain/), a phpc build and the pinned inputs below.

The [runner](run.py) sends the same offline requests to three framework fixtures under stock PHP, under a moved `phpc build --composer`, under a moved `phpc standalone --embedded --composer` executable for Laravel and Symfony and, on macOS, under a moved `phpc standalone --composer-vm` executable. It checks every response before it times anything. It separates cold process latency from warm in-process request latency and writes raw samples to a private JSON file.

## Inputs

The harness reuses existing pinned fixtures and runners. It creates no new dependency locks.

| Framework | Source | Pins |
|---|---|---|
| Laravel | [compatibility Laravel fixture](../../compatibility/applications/laravel/) routes, Blade view and shared `SeatPlan`, with a [benchmark entry](laravel/main.php) | Laravel 13.46.0 from the [Laravel dependency lock](../../compatibility/applications/laravel-dependencies/composer.lock) |
| Symfony | A [HttpKernel and Routing entry](symfony/main.php) with the same route, `SeatPlan` and configuration | Symfony HttpKernel and Routing 7.4.27 from the same lock |
| WordPress | The [WordPress probe's](../../compatibility/applications/wordpress/README.md) staging, configuration, theme and SQLite drop-in, with a [render entry](wordpress/main.php) | WordPress 7.1.5, SQLite Database Integration 3.2.1 and Composer 2.10.3, checked by SHA-256 |

The harness imports the installer and process helpers from [compatibility/applications/run.py](../../compatibility/applications/run.py) and the staging, inventory and database checks from [the WordPress probe](../../compatibility/applications/wordpress/check.py). Composer runs offline with Packagist, plugins and scripts disabled. Laravel and Symfony get an authoritative class map. WordPress uses its own loader. Symfony resolves only `symfony/http-kernel` and `symfony/routing` and their dependencies, 14 packages. Laravel resolves 75 packages.

## Requests

Every request is an in-memory GET. No socket, web server or database server is involved.

| Request | Laravel | Symfony | WordPress |
|---|---|---|---|
| `json`: `GET /halls/3` | 200 JSON from an injected service | 200 JSON from the same service | unsupported |
| `html`: rendered page | `GET /halls/5?poster=1`, 200 Blade | unsupported | `GET /`, 200 front page from SQLite |
| `missing`: `GET /halls/abc` | 404 JSON from the route constraint | 404 JSON from the route requirement | unsupported |

Each entry prints a normalized response: the status, the response headers sorted by name without `Date`, a blank line and the body without trailing whitespace. Laravel and Symfony read headers from the response object. The CLI SAPI discards `header()`, so WordPress records the headers that `WP::send_headers()` passes through the `wp_headers` filter, plus `http_response_code()`.

## Variants

- **stock** runs the staged entry with `php -n` from the SDK.
- **build** runs `phpc build --composer` once, moves the build to a new directory and renames the staged source away. It then runs the moved `app/main.php` with `php -n -d extension=native.so`. Stock and build use the same PHP binary and no OPcache or JIT.
- **vm** (macOS only) runs `phpc standalone --composer-vm` on the same staged source before it is renamed away, then moves the executable. The executable packages the SDK runtime found on `PATH` at build time and loads eligible vendor classes as [compiled Zend modules](https://nwidart.github.io/phpc/guides/composer/#compiled-vendor-modules-on-macos) through OPcache's file cache, with JIT off. Application files, the Composer bootstrap and vendor files that the compiler leaves on disk still compile from source. It runs with an empty `PATH` and a private `TMPDIR` for the launcher caches.
- **embedded** (Laravel and Symfony) runs `phpc standalone --embedded --composer --policy` on the same staged source, then moves the executable. It is one process: the executable links the PHP runtime of the SDK that holds the stock `php` and loads every packaged module, application files included, from its own payload. It runs with an empty `PATH`. The [resource policy](https://nwidart.github.io/phpc/guides/audit/#select-extensionless-scripts-and-omit-unused-resources) covers three files that contain `<?` and that the fixtures never run or read. It compiles Symfony's extensionless `error-handler/Resources/bin/patch-type-declarations` and `var-dumper/Resources/bin/var-dump-server` scripts as modules and omits `psr/log/README.md`. The harness writes the policy for each staged tree and lists only the files present. It does not change the pinned inputs. Symfony's `routing-1.0.xsd` from Routing 7.4.27 is on the [reviewed list](https://github.com/nWidart/phpc/blob/main/src/source.php).
- **vm-http** (Laravel only, with `--laravel-http`) is the same executable built with `--composer-vm --laravel-http`, which adds the experimental [Laravel HTTP options](https://nwidart.github.io/phpc/guides/composer/#experimental-laravel-http). It uses the same requests and checks.

## Correctness checks before timing

1. Stock output must equal the pinned bytes for every Laravel and Symfony request: exit 0, empty stderr and the exact normalized response. The WordPress stock page must exit 0 with empty stderr, status 200, an HTML content type and the pinned body.
2. Every moved candidate must match the stock exit status, stdout and stderr byte for byte.
3. A separate run of each candidate with `PHPC_TRACE=1` must produce the same status and stdout. Embedded and VM candidates also get `PHPC_VM_TRACE=1` and must print at least one `phpc_vm vendor/` line, which shows that a compiled module loaded instead of the vendor source. The harness records native call and VM module counts per request. The harness builds with the default selection rules. It removes the `PHPC_COST_MODEL=0` that the [compatibility environment](../../compatibility/applications/run.py) sets, so the default [scalar entry rule](https://nwidart.github.io/phpc/explanation/function-discovery/#scalar-entry-costs) keeps the one-line `SeatPlan::capacity` in Zend and the fixtures trace no native calls. The [19 December report](2026-12-19.md) predates this change: its builds compiled `capacity` and traced one native call for Laravel and Symfony `json` and `html`. VM candidates loaded 353 to 379 compiled vendor modules per Laravel request and 55 to 59 per Symfony request.
4. Every timed process must reproduce the stock output. In a warm process every response must equal the first, or the entry exits 70. The sample file must hold exactly the expected number of samples.

Any failure stops that framework, records the error in the JSON `failed` list and makes the runner exit 1. Check `failed` before using samples. WordPress stock installation is also verified by reading the SQLite database directly.

## Timing boundaries

- **Cold** (`--cold`, default 30 per variant and request) starts a fresh process for one request. Wall time from Python's `perf_counter_ns` includes process creation, PHP startup, autoloading, framework boot, the request, termination, output capture and exit. For VM variants it also includes the launcher's verification of its runtime, project and module caches and the child PHP process. The first correctness check extracts these caches, so cold VM samples exclude first-launch extraction. The [startup and packaging reports](../README.md#startup-and-packaging) measure extraction separately. Each process gets a new private directory. Laravel gets empty service, package, config, route, event and compiled view caches. WordPress gets a fresh copy of the installed SQLite database, made before the timer starts. Variant order alternates each round. OS file caches can be warm.
- **Warm** (`--warm-processes`, default 10, with `--requests` 500 and `--warmup` 100) runs one process per sample set. The first request boots the application and is excluded. The next `--warmup` requests are discarded. PHP's `hrtime` brackets each remaining request: request creation, `handle` and `terminate`. Normalization and comparison run outside the timer. Whole warm-process wall time is also recorded.
- WordPress warm requests are unsupported. WordPress defines constants and globals while loading, so one process serves one request.

## Unsupported configurations

The JSON `unsupported` map lists these with reasons:

- Symfony `html`: the pinned tree has no template engine. Twig uses a separate lock.
- WordPress `json`, `missing` and warm requests, as above. Plugin activation in a moved build is [a known blocker](../../compatibility/applications/wordpress/README.md#observed-limits).
- `phpc run`: compiles on every launch, so it measures the compiler.
- WordPress `vm`: `phpc standalone --composer-vm` takes modules only from Composer's class map. WordPress loads core with its own loader, so the build fails with `no eligible vendor classes, generate an optimized Composer class map`. The runner records this entry only when the build fails with exactly that message. Any other build failure stops WordPress.
- WordPress `embedded`: strict source-free packaging rejects 102 WordPress core assets that contain `<?`. `phpc build --composer` accepts the full tree.
- Laravel `embedded`: strict packaging refuses the fixture's `poster.blade.php` view with `Blade template requires precompilation`. The runner records this entry only when the build fails with exactly that line. Any other build failure stops Laravel. The Laravel tree has other blockers that the policy does not cover. Without the policy, the Laravel 13.46.0 audit blocks 172 files: 79 Blade templates, 81 code generator stubs and 8 Markdown files that contain `<?`, Carbon's `bin/carbon` and the two Symfony scripts above, and `symfony/polyfill-uuid/bootstrap85.php`, which PHP 8.4 cannot parse. A Laravel embedded build needs [precompiled Blade templates](https://github.com/nWidart/phpc/blob/main/examples/templates/README.md) and a reviewed policy for the rest.
- `--composer-vm --no-source`: source-free VM builds need precompiled Blade templates and an audited resource policy.
- `vm` outside macOS: the VM launcher is macOS only, so other hosts record this entry and run stock and build only.
- HTTP serving, worker pools, OPcache and JIT. VM variants use OPcache only to load their compiled modules, with JIT off.

## Private raw samples

`--output` must name a new file outside the repository. The runner creates it with mode 0600. It records the revision, phpc and PHP paths and hashes, platform and CPU count, settings, package versions and a version-map digest, commands, check results, load averages before and after each phase, errors, every cold wall time and every warm sample in run order. Keep the file private. Publish summaries only.

## Prepare inputs

Run from the repository root. Only these two steps need the network. Install the Laravel dependency tree as in [the compatibility guide](../../compatibility/applications/README.md#pinned-laravel-setup-for-php-83-and-84), with the SDK PHP first on `PATH`.

~~~sh
set -eu
export PHPC_EMBED_RUNTIME=/path/to/sdk/install
mkdir -p compatibility/.build
tree=$(mktemp -d "$PWD/compatibility/.build/laravel.XXXXXXXX")
mkdir "$tree/home"
cp compatibility/applications/laravel-dependencies/composer.json \
   compatibility/applications/laravel-dependencies/composer.lock "$tree/"
env -i PATH="$PHPC_EMBED_RUNTIME/bin:$PATH" HOME="$tree/home" \
    COMPOSER_HOME="$tree/home/composer" COMPOSER_CACHE_DIR="$tree/cache" \
    php -n "$(command -v composer)" --working-dir="$tree" \
    --no-plugins --no-scripts --no-interaction install --no-dev --prefer-dist
~~~

Download the three WordPress inputs into `inputs` as in [the WordPress probe](../../compatibility/applications/wordpress/README.md#acquire-the-pinned-inputs). The runner verifies their SHA-256 pins.

## Check and smoke test

These runs are not measurements. Any host load is acceptable.

~~~sh
python3 -B benchmarks/app-baseline/test_run.py
CARGO_BUILD_JOBS=2 cargo build --offline --locked
python3 -B benchmarks/app-baseline/run.py --check-only --laravel-http --phpc target/debug/phpc \
    --vendor "$tree/vendor" --wordpress-inputs "$inputs" --output "$(mktemp -d)/check.json"
python3 -B benchmarks/app-baseline/run.py --phpc target/debug/phpc \
    --vendor "$tree/vendor" --wordpress-inputs "$inputs" --output "$(mktemp -d)/smoke.json" \
    --cold 2 --warm-processes 2 --requests 20 --warmup 5
~~~

## Quiet measurement run

Use a release compiler at the revision under test and keep the machine otherwise idle. Stop other builds, benchmark runs and agents. Record the one-minute load average before starting. Keep `samples` outside the repository.

~~~sh
set -eu
CARGO_BUILD_JOBS=2 cargo build --offline --locked --release
git rev-parse HEAD
uptime
samples=$(mktemp -d "${TMPDIR:-/tmp}/phpc-app-baseline.XXXXXXXX")
python3 -B benchmarks/app-baseline/run.py --phpc target/release/phpc \
    --vendor "$tree/vendor" --wordpress-inputs "$inputs" \
    --output "$samples/run-1.json" | tee "$samples/run-1.txt"
uptime
~~~

Add `--laravel-http` to include the Laravel `vm-http` variant. Repeat into `run-2.json` and `run-3.json` without changing anything. The defaults give 30 cold processes per variant and request and 5,000 warm samples from 10 processes per variant and request.

Before writing a report, confirm `failed` is empty in each file and that the load averages stayed low. Compare medians across the three runs. Treat differences smaller than the spread between runs as noise. Follow the [report rules](../../AGENTS.md#write-benchmark-reports): give cold and warm results separately with p50, p95 and maximum, list the unsupported configurations and limitations, and record the hardware, OS, SDK, framework versions and tested revision.

# Embedded checkout CLI

**Result:** FrankenPHP started faster: one order with a reused cache took 37.0 ms vs 69.3 ms for phpc. phpc processed the buffered batch faster: 150,000 orders took 126.2 ms vs 324.1 ms. A phpc first launch with an empty cache took 1911.0 ms.\
**Setup:** Apple M3 Max, 16 cores, Darwin 27.2 arm64, PHP 8.4.29 on both sides, FrankenPHP 1.14.2, phpc standalone release build at `0d72791`. Busy host.\
**Status:** Current.

A [later re-run](rerun-2026-12-18.md) repeated the headline measurements on this page at `b94f892`.

This measures [embedded php-cli](https://frankenphp.dev/docs/embed/)
and a standalone phpc release build. It says nothing about HTTP workers.

One-minute load fell from 180 to 89 during the run. Treat the ratios as
directional. Repeat on an idle host before drawing deployment conclusions.

| Workload | Runtime | Median ms | p95 ms | Max ms |
|---|---|---:|---:|---:|
| One order, empty | phpc | 1911.0 | 2153.9 | 2459.1 |
| | FrankenPHP | 33.6 | 54.7 | 65.1 |
| One order, reused | phpc | 69.3 | 86.4 | 93.1 |
| | FrankenPHP | 37.0 | 48.7 | 50.9 |
| | PHP -n | 66.3 | 78.9 | 83.7 |
| 150,000 orders, reused | phpc | 126.2 | 188.5 | 377.4 |
| | FrankenPHP | 324.1 | 561.7 | 590.1 |
| | PHP -n | 248.4 | 365.2 | 468.8 |

Each row has 24 fresh processes after one untimed check, rotating launch
order within each workload. Times include process startup, pipe I/O and exit.
p95 uses nearest rank. All 192 timed runs exited cleanly with matching stdout.
The batch repeats three valid orders 50,000 times with buffered output.
Empty means a fresh TMPDIR each time, with OS caches left alone. Stock PHP
runs the source directly and has no package to extract.

The hybrid executable was 16.3 MiB and unpacked about 47 MiB including
the runtime. FrankenPHP was 95.2 MiB and embedded only the checkout script
as app data. It includes Caddy and uses a ZTS build with a reduced extension
list. Hybrid bundles the local NTS CLI. These differences affect both size
and timing. A separate trace confirmed native dispatch for the sample order.

## Reproduce from the project root on macOS arm64

Use PHP 8.4.29 and matching php-config. The upstream static build downloads
dependencies and may install missing tools via Homebrew. Use a fresh output
directory. The upstream builder uses a nightly static-php-cli toolchain.

~~~sh
set -e
cargo build --release --locked
out=$(mktemp -d)
mkdir "$out/app"
cp examples/checkout/checkout.php "$out/app/"
target/release/phpc standalone "$out/app/checkout.php" "$out/hybrid"
curl -fsSL https://github.com/php/frankenphp/archive/refs/tags/v1.14.2.tar.gz -o "$out/src.tar.gz"
tar -xzf "$out/src.tar.gz" -C "$out"
(
  cd "$out/frankenphp-1.14.2"
  FRANKENPHP_VERSION=v1.14.2 EMBED="$out/app" PHP_VERSION=8.4.29 \
    PHP_EXTENSIONS=ctype,filter,session,opcache PHP_EXTENSION_LIBS=brotli \
    bash build-static.sh
)
python3 benchmarks/frankenphp.py "$out/hybrid" \
  "$out/frankenphp-1.14.2/dist/frankenphp-mac-arm64" > "$out/results.json"
echo "$out/results.json"
~~~

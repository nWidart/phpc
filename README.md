# phpc

phpc compiles parts of a PHP application to native code and runs everything else in the normal PHP engine (Zend). It can serve a Composer or Laravel app from one executable containing a Rust HTTP server, PHP workers and public assets. It also packages CLI applications, including Symfony consoles.

> **Status: experimental prototype. Do not use it in production.** It is tested on macOS arm64 with PHP 8.3 and 8.4, on Debian 12 arm64 with PHP 8.4, and on Linux x86-64 with PHP 8.4 in the official Docker image. Expect breaking changes.

[Install phpc](website/src/content/docs/getting-started/install.md) · [Serve your first page](website/src/content/docs/tutorials/first-page.md) · [Deploy with Docker](docs/docker.md#start-an-existing-app-with-compose) · [Compile your first script](website/src/content/docs/tutorials/first-compile.md) · [Run the documentation site with benchmark graphs](website/README.md)

## What to expect

phpc compiles a function only when it can prove the native version behaves like PHP. Today that means functions in files with `declare(strict_types=1)` that do integer arithmetic, [read array keys](docs/function-discovery.md#array-key-reads), loop over counters or arrays, [scan string bytes](docs/function-discovery.md#string-lengths-and-byte-scans), or decode one checked JSON shape. Each native call checks its inputs and every overflow. When a check fails, phpc runs the original PHP code instead, so you get the same result and the same errors as stock PHP.

Composer builds can also analyze [selected dependencies](docs/composer.md#native-dependency-selection) with `PHPC_NATIVE_VENDOR`. The default keeps vendor code in Zend.

**A typical Laravel or Symfony app gets no speedup today.** Its code rarely matches these patterns, and framework code runs in Zend. The optional Laravel flags add guarded fast paths to Laravel's container and middleware handling. On the benchmark route they served 12% to 21% more requests per second than stock PHP. See [how it works](docs/how-it-works.md) and [the tradeoffs](#tradeoffs).

## Try phpc with Docker

With Docker running, try the [v0.2.0 release](https://github.com/nWidart/phpc/releases/tag/v0.2.0) on Linux amd64 or arm64, including Docker Desktop. The image includes a [demo](examples/demo.php). You need no checkout, PHP installation or compiler.

```sh
docker run --rm --network none -e PHPC_TRACE=1 nwidart/phpc-trial:v0.2.0
```

Expect `Direct call: 42` on stdout and both `native` and `fallback` on stderr. [Run your own script](website/src/content/docs/tutorials/first-compile.md) with a read-only mount. For web applications use the [Composer and Laravel starters](docs/first-page.md#docker-quickstart).

If the release is unavailable, [build the trial locally](docs/docker.md#try-a-script).

To save a Linux executable without installing a C compiler, use [`phpc compile --docker`](docs/docker.md#compile-a-linux-executable) with phpc 0.2.0 or later.

## Install phpc

To build CLI executables and HTTP servers on your computer, install the phpc SDK on Apple Silicon macOS or Debian 12 amd64/arm64. It includes a matching PHP, tokenizer, headers and OPcache. Your shell's PHP stays unchanged.

1. Install a C toolchain. On macOS, run `xcode-select --install`. On Debian 12, install the [compiler and platform libraries](docs/sdk.md#choose-a-target).

2. Install the SDK with Homebrew.

   ```sh
   brew install nwidart/tap/phpc
   ```

   Without Homebrew, download the installer from the [v0.2.0 release](https://github.com/nWidart/phpc/releases/tag/v0.2.0).

   ```sh
   curl -fsSLO https://github.com/nWidart/phpc/releases/download/v0.2.0/install-sdk.sh
   ```

   Read the script, then run it and put `phpc` on your PATH.

   ```sh
   sh install-sdk.sh
   export PATH="$HOME/.local/bin:$PATH"
   ```

3. Check the installation.

   ```sh
   phpc doctor
   ```

   Expect `OK  phpc run` and `OK  phpc compile`. If a check fails, [repair the installation](docs/installation.md).

The [installation guide](website/src/content/docs/getting-started/install.md) also covers [Composer projects](docs/packages.md#composer-project), upgrades and removal. See [Homebrew setup](docs/packages.md#homebrew) if you used the previous tap.

To develop the compiler against a system PHP installation, follow [the source setup](CONTRIBUTING.md#set-up). The compiler-only build requires a separate PHP installation and matching development files.

## Compile a script

Save this as `sum.php`:

```php
<?php
declare(strict_types=1);

function total(int $n): int {
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) {
        $sum += 3 * ($i & 255);
    }
    return $sum;
}

echo total((int) ($argv[1] ?? 1000000)), "\n";
```

With the SDK, compile once and run the executable on a compatible system. Choose a new output name.

```sh
phpc compile sum.php -o sum
PHPC_TRACE=1 ./sum 4
```

Expect `18` on stdout and `phpc_native_0 native` on stderr. The executable contains PHP. For a quick run without saving an executable, use `phpc run sum.php 4`. See [launch modes](docs/launch-modes.md) for directory builds and multi-file applications.

## Serve a compiled page

**Experimental quickstarts** · [CLI and relocated export](docs/first-page.md#cli-quickstart) · [Compose and plain Docker](docs/first-page.md#docker-quickstart)

With the SDK installed, run [`phpc serve`](docs/serve.md) in a Composer project with installed dependencies and built assets. Open the printed URL. Stop with Ctrl-C and restart after edits. Preview reuses unchanged builds. For Laravel, [review the inventory and configure runtime state](docs/serve.md#preview-laravel) before running `phpc serve --trust-laravel`.

After [installing a matching phpc SDK](docs/sdk.md) or [building from source](docs/web.md#prepare-the-builder), run these commands from a plain PHP or installed Composer project with a `public/index.php` or `index.php` entry.

```sh
phpc build --web -o ./site
./site
```

Open [localhost on port 8000](http://127.0.0.1:8000/). The executable contains the HTTP server, a pool of reusable PHP workers and [public assets](docs/web.md#package-public-assets) from the entry directory. Copy just the executable to a compatible host. See [web builds](docs/web.md) for entry selection, limitations and the HTTP smoke test. To build and serve with only Docker installed, use the [Compose starter](docs/docker.md#start-an-existing-app-with-compose) or [paired images](docs/docker.md#pin-both-images).

## Compile a Laravel app

For one executable with the Rust server, follow the [Laravel web guide](docs/laravel-web.md). After installing production dependencies and building Vite assets, inspect the inventory first. The second command boots your application in a staging copy, so run it only on a trusted checkout.

```sh
phpc audit --laravel public/index.php
phpc build --web --trust-laravel -o ../site
```

Supply the existing `APP_KEY`, an absolute writable `PHPC_STATE_DIR` and your usual database and session settings at runtime. Run `../site` to serve the application.

### Build directories for PHP and Artisan

Install production dependencies, then build the Artisan entry and the web entry:

```sh
cd my-app
composer install --no-dev --classmap-authoritative
mkdir -p ../build
phpc build --composer artisan ../build/cli
phpc build --composer public/index.php ../build/web
```

phpc prints a warning for each include it cannot follow, such as `public/index.php:10 unresolved include expression`. Laravel's maintenance-mode check causes that one, and the app runs without the file. Check the others.

The build leaves out `.env`, `storage/` and `bootstrap/cache/`. Put Laravel's writable files in a directory outside the build, and pass your configuration as environment variables:

```sh
state="$PWD/../state"
mkdir -p "$state/storage/framework/views" "$state/storage/framework/cache" "$state/storage/framework/sessions" "$state/storage/logs"
export LARAVEL_STORAGE_PATH="$state/storage"
export APP_PACKAGES_CACHE="$state/packages.php" APP_SERVICES_CACHE="$state/services.php"
export APP_CONFIG_CACHE="$state/config.php" APP_ROUTES_CACHE="$state/routes.php" APP_EVENTS_CACHE="$state/events.php"
: "${APP_KEY:?Supply your existing application key}"
export APP_KEY
export SESSION_DRIVER=file
```

Export the other values from your `.env` the same way. A fresh Laravel app stores sessions in a database that the build does not include, which is why the example sets `SESSION_DRIVER=file`.

Run Artisan, then serve HTTP with PHP's built-in server:

```sh
php -d variables_order=EGPCS -d "extension=$PWD/../build/cli/native.so" ../build/cli/app/artisan route:list
php -d variables_order=EGPCS -d "extension=$PWD/../build/web/native.so" -S 127.0.0.1:8000 \
  -t ../build/web/app/public ../build/web/app/public/index.php
```

Most `php.ini` files set `variables_order=GPCS`, which hides environment variables from `$_ENV` and `$_SERVER`. `EGPCS` makes them visible to Laravel. This `build --composer` directory build copies only PHP files from `public/`, so serve CSS, JavaScript and images from somewhere else.

To try the experimental Laravel flags, add `--laravel-http` after `--composer`. They support Laravel 13.46 and 13.48 only. See [Laravel options](docs/composer.md#experimental-laravel-http).

## Compile a Symfony app

```sh
cd my-app
APP_ENV=prod composer install --no-dev --classmap-authoritative
mkdir -p ../build
phpc build --composer bin/console ../build/cli
phpc build --composer public/index.php ../build/web
```

phpc warns about `config/preload.php`, which only OPcache preloading uses. The build leaves out `.env` files. Turn off dotenv and pass the configuration as environment variables:

```sh
export APP_RUNTIME_OPTIONS='{"disable_dotenv":true}'
export APP_ENV=prod APP_DEBUG=0 APP_SECRET=your-secret
export APP_CACHE_DIR="$PWD/../state/cache" APP_LOG_DIR="$PWD/../state/log"
php -d variables_order=EGPCS -d "extension=$PWD/../build/cli/native.so" ../build/cli/app/bin/console about
php -d variables_order=EGPCS -d "extension=$PWD/../build/web/native.so" -S 127.0.0.1:8000 \
  -t ../build/web/app/public ../build/web/app/public/index.php
```

## Ship one executable

`phpc standalone --embedded` links PHP, your application and its native code into one file for macOS or Linux. The target machine needs no PHP. It runs CLI entries such as Artisan or Symfony Console. For HTTP, use [a web build](#serve-a-compiled-page). Use the [phpc SDK](docs/sdk.md) or [build the pinned PHP 8.4.29 toolchain](docs/embedded.md). Both CLI and web builds can [limit the final executable size](docs/embedded.md#limit-the-final-executable-size) with `--binary-budget=BYTES`.

```sh
phpc standalone --embedded --composer bin/console ../build/my-command
../build/my-command about
```

Pass the same environment variables as for the build directory.

## Tradeoffs

- **Experimental web server.** [`build --web`](docs/web.md) serves concurrent requests with a bounded pool of PHP processes. Rust serves packaged assets while PHP is busy. See [tested Laravel versions and limitations](docs/laravel-web.md#tested-scope). The [Laravel pool benchmark](benchmarks/laravel/pool.md) uses a separate harness.
- **Little native code in typical apps.** Most application and framework code runs in Zend at stock speed.
- **Tiny calls get slower.** A native call costs more than a few PHP operations, so very short loops lose.
- **Slow first launch with the macOS launcher.** `phpc standalone` without `--embedded` unpacks a PHP runtime on first launch, which took 1.9 s.
- **Narrow platform support.** phpc works only with PHP 8.3 and 8.4 NTS on macOS and Linux. The [status note](#phpc) lists the tested combinations. The embedded runtime supports PHP 8.4.29 only. Windows is not supported: phpc compiles there, but it cannot build PHP extensions without `php-config`.

## Performance

All results come from one 16-core Apple M3 Max that was also running other work. Each page records the machine's load. Every row compares runs from the same benchmark. See [all benchmarks](benchmarks/README.md).

| Workload | Result | Details |
|---|---|---|
| Integer loop compiled as a whole | 37× faster than the same PHP without JIT. With tracing JIT enabled, hand-inlined PHP is just as fast. | [loops](benchmarks/loops.md) |
| Loop over an empty order | Stock PHP is faster: 16.5 ns vs 23.6 ns per call. | [loops](benchmarks/loops.md) |
| 150,000 JSON orders in one process | 126 ms, vs 248 ms for PHP and 324 ms for FrankenPHP. | [FrankenPHP](benchmarks/frankenphp.md) |
| One JSON order per process, macOS launcher | 69 ms, vs 66 ms for PHP and 37 ms for FrankenPHP. First launch 1.9 s. | [FrankenPHP](benchmarks/frankenphp.md) |
| Laravel requests in one process, no server | 4,419 req/s with `--laravel-http`, vs 3,663 for stock PHP. Go and Rust versions of the route: 36,846 and 55,555. | [Laravel](benchmarks/laravel/README.md) |
| Laravel, 8 worker processes over local TCP | 32,650 req/s for a standalone build with `--laravel-http` options, vs 23,269 for stock PHP. Go and Rust: 62,060 and 51,778. | [worker pool](benchmarks/laravel/pool.md) |
| Laravel CLI, one request per process | 35 ms embedded, vs 108 ms with the macOS launcher. | [embedded](docs/embedded.md#earlier-fixed-profile-macos-startup-measurement) |

## Documentation

- [Documentation index](docs/README.md)
- [Command reference](docs/cli.md)
- [Benchmarks](benchmarks/README.md)
- [Roadmap](docs/plan.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

phpc is licensed under the [MIT license](LICENSE). This covers phpc and the code it generates. Executables built with `phpc standalone` or `phpc build --web` also contain the PHP runtime, which uses the [PHP License](https://www.php.net/license/). Check its terms before you distribute them.

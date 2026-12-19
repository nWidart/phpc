# phpc

phpc compiles parts of a PHP application to native code and runs everything else in the normal PHP engine (Zend). It can serve a Composer or Laravel app from one executable containing a Rust HTTP server, PHP workers and public assets. It also packages CLI applications, including Symfony consoles.

> **Status: experimental prototype. Do not use it in production.** It is tested on macOS arm64 with PHP 8.3 and 8.4, on Debian 12 arm64 with PHP 8.4, and on Linux x86-64 with PHP 8.4 in the official Docker image. Expect breaking changes.

[Documentation](https://nwidart.github.io/phpc/) · [Install phpc](https://nwidart.github.io/phpc/getting-started/install/) · [Serve your first page](https://nwidart.github.io/phpc/tutorials/first-page/) · [Compile your first script](https://nwidart.github.io/phpc/tutorials/first-compile/) · [Deploy with Docker](https://nwidart.github.io/phpc/guides/docker/) · [Benchmarks](https://nwidart.github.io/phpc/reference/benchmarks/)

## What to expect

phpc compiles a function only when it can prove the native version behaves like PHP. Today that means functions in files with `declare(strict_types=1)` that do integer arithmetic, [read array keys](https://nwidart.github.io/phpc/explanation/function-discovery/#array-key-reads), loop over counters or arrays, [scan string bytes](https://nwidart.github.io/phpc/explanation/function-discovery/#string-lengths-and-byte-scans), or decode one checked JSON shape. Each native call checks its inputs and every overflow. When a check fails, phpc runs the original PHP code instead, so you get the same result and the same errors as stock PHP.

Composer builds can also analyze [selected dependencies](https://nwidart.github.io/phpc/guides/composer-builds/#native-dependency-selection) with `PHPC_NATIVE_VENDOR`. The default keeps vendor code in Zend.

**A typical Laravel or Symfony app gets no speedup today.** Its code rarely matches these patterns, and framework code runs in Zend. The optional Laravel flags add guarded fast paths to Laravel's container and middleware handling. On the benchmark route they served 12% to 21% more requests per second than stock PHP. See [how it works](https://nwidart.github.io/phpc/explanation/how-it-works/) and [the tradeoffs](#tradeoffs).

## Try phpc with Docker

With Docker running, try the [v0.2.0 release](https://github.com/nWidart/phpc/releases/tag/v0.2.0) on Linux amd64 or arm64, including Docker Desktop. The image includes a [demo](examples/demo.php). You need no checkout, PHP installation or compiler.

```sh
docker run --rm --network none -e PHPC_TRACE=1 nwidart/phpc-trial:v0.2.0
```

Expect `Direct call: 42` on stdout and both `native` and `fallback` on stderr. [Run your own script](https://nwidart.github.io/phpc/tutorials/first-compile/) with a read-only mount. For web applications use the [Composer and Laravel starters](https://nwidart.github.io/phpc/guides/quickstart/#docker-quickstart).

If the release is unavailable, [build the trial locally](https://nwidart.github.io/phpc/guides/docker-builds/#try-a-script).

To save a Linux executable without installing a C compiler, use [`phpc compile --docker`](https://nwidart.github.io/phpc/guides/docker-builds/#compile-a-linux-executable) with phpc 0.2.0 or later.

## Install phpc

To build CLI executables and HTTP servers on your computer, install the phpc SDK on Apple Silicon macOS or Debian 12 amd64/arm64. It includes a matching PHP, tokenizer, headers and OPcache. Your shell's PHP stays unchanged.

1. Install a C toolchain. On macOS, run `xcode-select --install`. On Debian 12, install the [compiler and platform libraries](https://nwidart.github.io/phpc/guides/sdk/#choose-a-target).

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

   Expect `OK  phpc run` and `OK  phpc compile`. If a check fails, [repair the installation](https://nwidart.github.io/phpc/getting-started/check/).

The [installation guide](https://nwidart.github.io/phpc/getting-started/install/) also covers [Composer projects](https://nwidart.github.io/phpc/guides/packages/#composer-project), upgrades and removal. See [Homebrew setup](https://nwidart.github.io/phpc/guides/packages/#homebrew) if you used the previous tap.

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

Expect `18` on stdout and `phpc_native_0 native` on stderr. The executable contains PHP. For a quick run without saving an executable, use `phpc run sum.php 4`. See [launch modes](https://nwidart.github.io/phpc/reference/launch-modes/) for directory builds and multi-file applications.

## Serve a compiled page

**Experimental quickstarts** · [CLI and relocated export](https://nwidart.github.io/phpc/guides/quickstart/#cli-quickstart) · [Compose and plain Docker](https://nwidart.github.io/phpc/guides/quickstart/#docker-quickstart)

With the SDK installed, run [`phpc serve`](https://nwidart.github.io/phpc/guides/preview/) in a Composer project with installed dependencies and built assets. Open the printed URL. Stop with Ctrl-C and restart after edits. Preview reuses unchanged builds. For Laravel, [review the inventory and configure runtime state](https://nwidart.github.io/phpc/guides/preview/#preview-laravel) before running `phpc serve --trust-laravel`.

After [installing phpc](https://nwidart.github.io/phpc/getting-started/install/) or [building from source](https://nwidart.github.io/phpc/guides/web-builds/#prepare-the-builder), run these commands from a plain PHP or installed Composer project with a `public/index.php` or `index.php` entry.

```sh
phpc build --web -o ./site
./site
```

Open [localhost on port 8000](http://127.0.0.1:8000/). The executable contains the HTTP server, a pool of reusable PHP workers and [public assets](https://nwidart.github.io/phpc/guides/web-builds/#package-public-assets) from the entry directory. Copy just the executable to a compatible host. See [web builds](https://nwidart.github.io/phpc/guides/web-builds/) for entry selection, limitations and the HTTP smoke test. To build and serve with only Docker installed, use the [Compose starter](https://nwidart.github.io/phpc/guides/docker-builds/#start-an-existing-app-with-compose) or [paired images](https://nwidart.github.io/phpc/guides/docker-builds/#pin-both-images).

## Package an application

Each guide lists the inputs, the commands and the runtime settings.

- [Serve a Laravel app](https://nwidart.github.io/phpc/guides/laravel/) from one executable, or build directories for PHP and Artisan.
- [Build a Symfony app](https://nwidart.github.io/phpc/guides/symfony/) for the console and the web entry.
- [Build a CLI executable](https://nwidart.github.io/phpc/guides/executable/) that contains PHP, for entries such as Artisan or Symfony Console.
- [Deploy with Docker Compose](https://nwidart.github.io/phpc/guides/docker/) when only Docker is installed.
- [Choose a build format](https://nwidart.github.io/phpc/reference/builds/) to compare directories, bundles and executables.

## Tradeoffs

- **Experimental web server.** [`build --web`](https://nwidart.github.io/phpc/guides/web-builds/) serves concurrent requests with a bounded pool of PHP processes. Rust serves packaged assets while PHP is busy. See [tested Laravel versions and limitations](https://nwidart.github.io/phpc/guides/laravel-web/#tested-scope). The [Laravel pool benchmark](benchmarks/laravel/pool.md) uses a separate harness.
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
| Laravel CLI, one request per process | 35 ms embedded, vs 108 ms with the macOS launcher. | [embedded](https://nwidart.github.io/phpc/guides/embedded/#earlier-fixed-profile-macos-startup-measurement) |

## Documentation

All documentation lives on the [documentation site](https://nwidart.github.io/phpc/). Its source is in [website](website/README.md).

- [Getting started](https://nwidart.github.io/phpc/getting-started/install/): install phpc and check the installation.
- [Tutorials](https://nwidart.github.io/phpc/tutorials/first-compile/): compile a script, serve a page and watch a fallback.
- [How-to guides](https://nwidart.github.io/phpc/guides/web/): serve, package and deploy an application.
- [Command reference](https://nwidart.github.io/phpc/reference/commands/): commands, flags and environment variables.
- [How phpc works](https://nwidart.github.io/phpc/explanation/how-it-works/) and the [roadmap](https://nwidart.github.io/phpc/explanation/roadmap/).
- [Benchmarks](benchmarks/README.md): all measured results and how to reproduce them.
- [PHP language parity](compatibility/README.md): PHPT tests against stock PHP and phpc.
- [Examples](examples): [framework fixtures](examples/frameworks/README.md), a [checkout CLI](examples/checkout/README.md), an [offline Composer app](examples/composer/README.md) and [Blade templates](examples/templates/README.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

phpc is licensed under the [MIT license](LICENSE). This covers phpc and the code it generates. Executables built with `phpc standalone` or `phpc build --web` also contain the PHP runtime, which uses the [PHP License](https://www.php.net/license/). Check its terms before you distribute them.

# Framework CLI fixtures

Run from the repository root with Composer 2 and PHP 8.4 with the required
extensions available under `php -n` (including mbstring and OpenSSL).

```sh
cargo build --release
out=$(mktemp -d)
examples/frameworks/setup.sh "$out"
export PHPC_STATE_DIR="$out/state"
export APP_KEY="$(php -n -r 'echo "base64:", base64_encode(random_bytes(32));')"
```

Setup needs fresh `symfony` and `laravel` paths. It installs the locked
production dependencies with authoritative class maps, plugins and scripts
disabled. Composer uses its cache first. To require a fully cached install,
prefix the setup command with `COMPOSER_DISABLE_NETWORK=1`. This also requires
the cached Packagist metadata and archive for `laravel/laravel` v13.11.0.

```sh
php -n "$out/symfony/console.php" quote
target/release/phpc run "$out/symfony/console.php" quote

php -n "$out/laravel/artisan" list
target/release/phpc run "$out/laravel/artisan" list

php -n "$out/laravel/request.php" json
target/release/phpc run "$out/laravel/request.php" json
php -n "$out/laravel/request.php" blade
target/release/phpc run "$out/laravel/request.php" blade
```

Symfony Console 7.4.27 resolves the command through Symfony DependencyInjection
and prints `Subtotal: 3600`. Laravel Framework 13.46.0 uses the skeleton's
Artisan entry. Both HTTP modes issue `GET /quote` through the HTTP kernel and
web middleware with different Accept headers. The route middleware supplies
EUR. The controller calls the injected `Pricing::total(1200, 3)` and adds 99
via `QuoteController::adjust`. Expect one line per invocation.

```text
{"currency":"EUR","total":3699}
<p>Total: 3699 cents (EUR)</p>
```

Keep the key in the environment. Use a private, absolute state path outside
the project for each installation. Laravel writes service and package manifests,
compiled Blade views and logs there. No database, web server, `.env`,
`storage/` or `bootstrap/cache/` in the project is needed for these commands.

For a macOS executable that renders the HTTP fixture from compiled Zend modules, see the [template guide](../templates/README.md). The strict bootstrap uses a packaged view adapter. The ordinary PHP example keeps Laravel’s normal Blade compiler.

## Warm requests

```sh
time php -n "$out/laravel/request.php" json 1000
time target/release/phpc run "$out/laravel/request.php" json 1000
```

Replace `json` with `blade` to time rendering. Run each mode once first to
populate on-disk caches. Each timed process includes one application boot,
creates a new request per iteration, calls the kernel's `handle` and
`terminate`, fails on any non-200 response and prints only the last body.
The count defaults to one and includes the first request.

## Build and relocate

With the projects and environment above, use a fresh output name for each build.

~~~sh
target/release/phpc discover "$out/laravel/request.php" > "$out/manifest.json"
target/release/phpc build --composer "$out/laravel/request.php" "$out/web"
PHPC_TRACE=1 php -n -d "extension=$out/web/native.so" "$out/web/app/request.php" json

target/release/phpc standalone --composer "$out/symfony/console.php" "$out/console"
target/release/phpc standalone --composer "$out/laravel/artisan" "$out/artisan"
target/release/phpc standalone --composer "$out/laravel/request.php" "$out/http"
"$out/console" quote
"$out/artisan" list
PHPC_TRACE=1 "$out/http" json
"$out/http" blade
~~~

The JSON and Blade paths each emit `phpc_native_1 native` for the injected service
then `phpc_native_0 native` for the controller adjustment when tracing is enabled.
Symfony emits `phpc_native_0 native`. Artisan listing exercises the framework
without calling either method. See [discovery and packaging limits](https://nwidart.github.io/phpc/guides/composer-builds/).

For a compiled vendor build, use `--composer-vm` with a fresh output name.
The VM trace should include Laravel's `Illuminate/Foundation/Application.php`.
The [startup comparison](../../benchmarks/startup.md) checks both traces separately.

~~~sh
target/release/phpc standalone --composer-vm "$out/laravel/request.php" "$out/http-vm"
PHPC_VM_TRACE=1 "$out/http-vm" blade
PHPC_STARTUP_TRACE=1 "$out/http-vm" json
~~~

The HTTP fixture is an in-process request driver. It does not listen on a port.
It clears the in-memory session attributes after Laravel saves each request.
Without that reset, the reused array store can give different sessions the
same CSRF token. The [loopback benchmark](../../benchmarks/laravel/README.md)
checks two alternating cookie jars. This is a fixture-specific reset and
does not establish general request isolation for a persistent worker.
When running just the copied Laravel executables, set `PHPC_STATE_DIR` to a
private absolute path and supply an external `APP_KEY`. If PHP is unavailable
on the target, provision the key before moving the executable.

The [benchmark](../../benchmarks/frameworks.md) creates its own installations,
compares stock PHP with both build modes, removes the installations and checks
the relocated executables. It also measures warm requests with a timer starting
after the first complete request.

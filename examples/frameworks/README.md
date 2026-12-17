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

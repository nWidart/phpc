---
title: Serve a Laravel app
description: Preview Laravel 13 with Blade and Vite, then run it from a single executable.
---

Use a configured Laravel 13 application with the standard `public/index.php` and a standard `bootstrap/app.php` that returns an application. The executable runs that front controller and Laravel's HTTP kernel with embedded PHP on the [Rust HTTP server](../web/#export-one-executable). It needs no Artisan server. It can serve the app even when phpc finds zero native functions. To boot the application once per web worker instead of once per request, see [persistent workers](../persistent-workers/#run-a-laravel-application).

For a container build, follow [Docker Compose](../docker/). For a separate Artisan command, use a [PHP directory build](#build-directories-for-php-and-artisan).

## Check what will ship

Use a clean, trusted production checkout with the [phpc SDK](../../getting-started/install/), Composer 2, PHP, Node 24 and both lockfiles. Build on the target OS and architecture. Keep production credentials off the builder. The build needs Composer dependencies installed and Vite assets built. Review the frontend scripts first. In the app root, run

```sh
composer install --no-dev --classmap-authoritative --no-plugins --no-scripts
npm ci --ignore-scripts
npm run build
phpc audit --laravel public/index.php
```

Use `npm install` for a skeleton without an npm lockfile. Skip the frontend commands for apps without a frontend build. Package managers and frontend builds run separately from the passive phpc audit.

To keep the inventory for review, write it to a file.

```sh
phpc audit --laravel public/index.php > ../inventory.json
```

The audit inspects files without booting Laravel. **Check `plan.blocked` even when the command succeeds.** Resolve each blocker before building. Review `warnings` and the exclusions in `plan.excluded`. Check the Blade and Vite inventory, including `blade` and `private_assets`. The standard skeleton's `public/index.php:10 unresolved include expression` refers to the optional maintenance file in storage. The executable omits this file. Investigate other unresolved includes. For missing Vite assets, confirm that `public/build/manifest.json` and the files it names exist.

:::caution
**Only for a trusted application**, use `--trust-laravel`, and only after reviewing the application. The flag allows phpc to boot a disposable copy, run its service providers and compile Blade views with your permissions. Build without production secrets and inspect generated assets for sensitive values.
:::

## Preview a route

Preview a configured application that has an existing key and external state.

Supply the existing `APP_KEY`, `APP_URL`, database, session and cache settings through your environment manager. phpc excludes the project's `.env`. Use production settings with debugging off. Use an existing schema and the drivers your app expects. phpc never generates a key, migrates a database or switches drivers.

Choose an absolute, private, writable state path outside the checkout. Its parent must exist. This example reserves a path for one test app.

```sh
export APP_KEY="${APP_KEY:?Supply your existing application key}"
export PHPC_STATE_DIR="$HOME/.my-app-test-state"
phpc serve --trust-laravel
```

Open [your app](http://127.0.0.1:8000/). The configured skeleton should show the styled welcome page at the printed URL. Check its CSS, submit a form and follow the redirect. Press Ctrl-C and repeat the preview command with the same flag, key and state path. The trust flag is required again on warm starts. Confirm the session survives.

The builder excludes project `.env` files, passes only PATH to Blade preparation and suppresses provider output. Trusted providers still run with your permissions. Check source literals, generated views and JavaScript for embedded secrets. Application responses and logs remain under application control.

Existing sessions and storage remain external. Each changed image gets its own generated caches.

## Export and restart

Build the executable, then run it.

```sh
phpc build --web --trust-laravel -o ../site
../site
```

Use a fresh executable path. Copy just `site` to a [compatible host](../web/#export-one-executable). Supply the same runtime settings through the runtime environment: the application's existing `APP_KEY`, database, session, cache and other configuration. Keep the state directory across replacements. Run from the deployment directory.

```sh
: "${APP_KEY:?Supply your existing application key}"
export APP_KEY
export PHPC_STATE_DIR="$PWD/state"
./site --port 8080
```

Open [the application](http://127.0.0.1:8080/). Use [server flags](../web/#run-the-executable) to set the address, concurrency and timeouts.

For a container, set `PHPC_HOST=0.0.0.0`, mount a writable private volume at `PHPC_STATE_DIR`, inject secrets at runtime and install the libraries shown by `ldd ./site` in the matching Linux image. Keep the executable and state on separate mounts.

If startup fails, check the key and state ownership. For database sessions, check the connection and sessions table. See [runtime state](#runtime-state) for SQLite paths and [tested scope](#tested-scope) for custom bootstraps and extension limits.

## Runtime state

Use an absolute, private `PHPC_STATE_DIR` per application and environment. The worker can create its last directory. The runtime user must own it and have write and search access. Keep it outside the document root and protect it from untrusted writers. Startup fails before readiness when the key is absent or the state directory is unusable.

Workers share `storage/` and use separate generated caches per build.

| Location under the state directory | Contents |
| --- | --- |
| `storage/` | Shared Laravel storage, logs, file cache and file sessions |
| `releases/<image SHA-256>/` | Package and service manifests, config, route and event cache paths, and compiled view directory |

Workers set `LARAVEL_STORAGE_PATH`, Laravel's five `APP_*_CACHE` paths and `VIEW_COMPILED_PATH`. A changed image gets fresh generated code. Keep the same state directory and existing key across restarts. Remove old release directories only after their workers stop.

The skeleton defaults to database sessions. Provide an existing schema and the configured driver, or explicitly choose a driver suitable for your app. For SQLite set `DB_DATABASE` to an absolute, writable external database path. Keep file uploads and other mutable data external. Public storage symlinks are skipped.

## What the builder does

- Discovery reads Composer metadata, follows the installed dependency tree and inspects PHP tokens. Neither audit nor the ordinary web build boots the application. The Laravel audit applies the [reviewed HTTP policy](https://github.com/nWidart/phpc/blob/main/examples/templates/http.json) only to exact names found in this installation. It classifies extensionless commands and omits specific documentation and generator stubs. Unknown PHP-bearing resources stay blocked.
- To replace that list, pass `--policy ../policy.json` immediately after `--laravel` for audit and after `--trust-laravel` for build. Supply the complete reviewed [modules and exclude lists](../audit/#select-extensionless-scripts-and-omit-unused-resources). The same restrictions on file types and known code dependencies apply. Laravel preparation owns the template mappings.
- The trusted step copies discovered files and private metadata into temporary storage. It leaves out project `.env` files, writable storage and bootstrap caches, and passes only the builder's PATH to PHP. It runs the [Blade adapter](https://github.com/nWidart/phpc/blob/main/examples/templates/blade.php) and verifies source and generated PHP hashes during [strict packaging](../audit/). The copy isolates ordinary framework writes. Application code still has the build user's permissions and can contact services or bake values into output.
- The staged bootstrap loads the original bootstrap from the same directory and registers a [view engine adapter](https://github.com/nWidart/phpc/blob/main/examples/frameworks/laravel/bootstrap/compiled-views.php). Packaged views execute as Zend modules at their original logical paths. Eligible application methods can run natively. Framework-specific HTTP optimizations are unnecessary.
- Rust serves [public assets](../web/#package-public-assets). The default `public/build/manifest.json`, optional version 1 `fonts-manifest.json` and its font stylesheet are readable by Laravel. The JSON files stay private. The audit checks simple literal `@vite` entries, imports and listed outputs against the public inventory. Run the frontend build even for the skeleton's conditional `@vite` directive.

## Build directories for PHP and Artisan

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

To try the experimental Laravel flags, add `--laravel-http` after `--composer`. They support Laravel 13.46 and 13.48 only. See [Laravel options](../composer/#experimental-laravel-http).

## Tested scope

The web executable is verified on macOS arm64 and Debian 12 arm64 with Laravel skeleton 13.11.0, framework 13.46.0 and the full PHP 8.4.29 NTS SDK. A separate read-only Debian container using the base private build served the unmodified skeleton as a non-root user with the executable, `libonig5`, `libsqlite3-0`, `libssl3`, `libxml2` and a writable state mount. Other platforms remain unverified.

Keep the full profile for this example, including OpenSSL, mbstring, ctype, DOM/XML, fileinfo, session, tokenizer, PDO and pdo_sqlite. Check the [runtime profile](../toolchain/#runtime-profile) against your dependencies. The [phpc SDK](../sdk/#check-extension-requirements) adds curl and PDO MySQL to the base private build. PDO PostgreSQL requires a different runtime. The tests below use SQLite.

Custom bootstraps that depend on the exact bootstrap filename, providers needing build-time secrets or services, custom Vite paths, dynamic asset references, third-party template engines, generated PHP and arbitrary filesystem reads need separate support or verification. The audit cannot prove every runtime lookup or detect secrets in source literals, generated views and frontend assets.

## Reproduce the comparison

From the repository root with the builder environment, Composer 2, npm and Python 3, create a fresh test application. Use this disposable skeleton for the test. The test adds routes and uses its own keys and SQLite schema.

```sh
fixture=$(mktemp -d)
composer --no-plugins --no-scripts create-project --no-install laravel/laravel "$fixture/app" v13.11.0
cp examples/frameworks/laravel/composer.lock "$fixture/app/"
composer --no-plugins --no-scripts --working-dir="$fixture/app" install --no-dev --classmap-authoritative
(cd "$fixture/app" && npm install --ignore-scripts && npm run build)
python3 tests/fixtures/web/laravel.py "$(command -v phpc)" "$fixture/app"
```

The [comparison](https://github.com/nWidart/phpc/blob/main/tests/fixtures/web/laravel.py) records stock PHP responses before moving each binary, deleting its build tree and launching with an empty PATH. On macOS it also denies reads of the build and fixture paths with `sandbox-exec` when available. It compares the styled welcome page, asset bytes, a missing route, a CSRF form, rejected cross-client token, redirect and JSON responses for two returning clients before and after restart. The zero-native app uses file sessions. The quote fixture exercises two native methods and database sessions. Both deployments use the same state root and must create distinct release directories.

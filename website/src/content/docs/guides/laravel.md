---
title: Serve a Laravel app
description: Preview Laravel 13 with Blade and Vite, then run it from a single executable.
---

Use a configured Laravel 13 application with `public/index.php` and the standard `bootstrap/app.php`. The executable runs Laravel's HTTP kernel with embedded PHP. It needs no Artisan server.

For a container build, follow [Docker Compose](../docker/). For a separate Artisan command, use a [PHP directory build](#build-directories-for-php-and-artisan).

## Check what will ship

Use a clean checkout with the [phpc SDK](../../getting-started/install/), Composer 2, PHP, Node 24 and both lockfiles. Review the frontend scripts first. In the app root, run

```sh
composer install --no-dev --classmap-authoritative --no-plugins --no-scripts
npm ci --ignore-scripts
npm run build
phpc audit --laravel public/index.php
```

The audit inspects files without booting Laravel. **Check `plan.blocked` even when the command succeeds.** Resolve blockers, review warnings and exclusions, and check the Blade and Vite inventory. The standard skeleton's `public/index.php:10 unresolved include expression` refers to the optional maintenance file in storage. Investigate other unresolved includes. For missing Vite assets, confirm that `public/build/manifest.json` and the files it names exist.

:::caution
Use `--trust-laravel` only after reviewing the application. The builder boots a disposable copy, runs service providers and compiles Blade views with your permissions. Build without production secrets and inspect generated assets for sensitive values.
:::

## Preview a route

Supply the existing `APP_KEY`, `APP_URL`, database, session and cache settings through your environment manager. phpc excludes the project's `.env`. Keep debugging off. Use an existing schema and the drivers your app expects. phpc never generates a key or runs migrations.

Choose an absolute, private, writable state path outside the checkout. Its parent must exist. This example reserves a path for one test app.

```sh
export APP_KEY="${APP_KEY:?Supply your existing application key}"
export PHPC_STATE_DIR="$HOME/.my-app-test-state"
phpc serve --trust-laravel
```

Open [your app](http://127.0.0.1:8000/). Check its CSS, submit a form and follow the redirect. Press Ctrl-C and repeat the preview command with the same flag, key and state path. Confirm the session survives.

## Export and restart

```sh
phpc build --web --trust-laravel -o ../site
../site
```

Use a fresh executable path. On a [compatible host](../web/#export-one-executable), supply the same runtime settings and keep the state directory across replacements. Workers share `storage/` and use separate generated caches per build. Store uploads externally. Public storage symlinks are skipped.

If startup fails, check the key and state ownership. For database sessions, check the connection and sessions table. See [runtime state and tested layouts](../laravel-web/#runtime-state) for SQLite paths, custom bootstraps and extension limits.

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

To try the experimental Laravel flags, add `--laravel-http` after `--composer`. They support Laravel 13.46 and 13.48 only. See [Laravel options](../composer-builds/#experimental-laravel-http).

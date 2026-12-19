---
title: Build a Laravel app
---

For the experimental HTTP server, see the [CLI and Docker quickstarts](https://github.com/nWidart/phpc/blob/main/docs/first-page.md).

Use a clean test checkout with Composer 2. Replace `my-app` with its directory. Export your existing `APP_KEY` in the same shell. Use the same PHP build to compile and run the app. Choose fresh output paths.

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
export APP_KEY="${APP_KEY:?Export your application key first}"
export SESSION_DRIVER=file
```

Export the other values from your `.env` the same way. A fresh Laravel app stores sessions in a database that the build does not include, which is why the example sets `SESSION_DRIVER=file`.

Run Artisan, then serve HTTP with PHP's built-in server:

```sh
php -d variables_order=EGPCS -d "extension=$PWD/../build/cli/native.so" ../build/cli/app/artisan route:list
php -d variables_order=EGPCS -d "extension=$PWD/../build/web/native.so" -S 127.0.0.1:8000 \
  -t ../build/web/app/public ../build/web/app/public/index.php
```

Most `php.ini` files set `variables_order=GPCS`, which hides environment variables from `$_ENV` and `$_SERVER`. `EGPCS` makes them visible to Laravel. The build copies only PHP files from `public/`, so serve CSS, JavaScript and images from somewhere else.

To try the experimental Laravel flags, add `--laravel-http` after `--composer`. They support Laravel 13.46 and 13.48 only. See [Laravel options](https://github.com/nWidart/phpc/blob/main/docs/composer.md#experimental-laravel-http).

Open `http://127.0.0.1:8000` to test a route. Use this server only for local testing.

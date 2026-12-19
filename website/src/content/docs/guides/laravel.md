---
title: Serve a Laravel app
description: Preview Laravel 13 with Blade and Vite, then run it from a single executable.
---

Use a configured Laravel 13 application with `public/index.php` and the standard `bootstrap/app.php`. The executable runs Laravel's HTTP kernel with embedded PHP. It needs no Artisan server.

For a container build, follow [Docker Compose](../docker/). For a separate Artisan command, keep the [PHP directory build](https://github.com/nWidart/phpc#build-directories-for-php-and-artisan).

## Check what will ship

Use a clean checkout with the [phpc SDK](https://github.com/nWidart/phpc/blob/main/docs/sdk.md), Composer 2, PHP, Node 24 and both lockfiles. Review the frontend scripts first. In the app root, run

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

If startup fails, check the key and state ownership. For database sessions, check the connection and sessions table. See [runtime state and tested layouts](https://github.com/nWidart/phpc/blob/main/docs/laravel-web.md#runtime-state) for SQLite paths, custom bootstraps and extension limits.

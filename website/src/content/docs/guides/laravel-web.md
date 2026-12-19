---
title: Serve a Laravel app from one executable
---

Start with a configured Laravel 13 application that uses the standard `public/index.php` and returns an application from `bootstrap/app.php`. The executable runs that front controller on the [Rust HTTP server](../web-builds/). It can serve the app even when phpc finds zero native functions.

## Build and run

For a configured application with an existing key and external state, [preview locally with `phpc serve --trust-laravel`](../preview/#preview-laravel).

[Prepare the builder](../web-builds/#prepare-the-builder) on the target OS and architecture. Use a clean, trusted production checkout with Composer dependencies installed and Vite assets built. Keep production credentials off the builder. From the application root, review the inventory first.

```sh
composer install --no-dev --classmap-authoritative --no-plugins --no-scripts
npm ci
npm run build
phpc audit --laravel public/index.php > ../inventory.json
```

Use `npm install` for a skeleton without an npm lockfile. Skip the frontend commands for apps without a frontend build. Package managers and frontend builds run separately from the passive phpc audit.

Check `warnings`, `plan.excluded`, `plan.blocked`, `blade` and `private_assets`. The audit can exit successfully with blockers. Resolve each blocker before building. The skeleton's `public/index.php:10 unresolved include expression` is the conditional maintenance file in storage. The executable omits this file. Investigate other unresolved includes.

**Only for a trusted application**, allow phpc to boot a disposable copy and run its providers and Blade compiler.

```sh
phpc build --web --trust-laravel -o ../site
```

Copy just `site` to a compatible host. Supply the application's existing `APP_KEY`, database, session, cache and other configuration through the runtime environment. Run from the deployment directory.

```sh
: "${APP_KEY:?Supply your existing application key}"
export APP_KEY
export PHPC_STATE_DIR="$PWD/state"
./site --port 8080
```

Open [the application](http://127.0.0.1:8080/). Use [server flags](../web-builds/#run-the-executable) to set the address, concurrency and timeouts. For a container, set `PHPC_HOST=0.0.0.0`, mount a writable private volume at `PHPC_STATE_DIR`, inject secrets at runtime and install the libraries shown by `ldd ./site` in the matching Linux image. Keep the executable and state on separate mounts.

## What the builder does

- Discovery reads Composer metadata, follows the installed dependency tree and inspects PHP tokens. Neither audit nor the ordinary web build boots the application. The Laravel audit applies the [reviewed HTTP policy](https://github.com/nWidart/phpc/blob/main/examples/templates/http.json) only to exact names found in this installation. It classifies extensionless commands and omits specific documentation and generator stubs. Unknown PHP-bearing resources stay blocked.
- To replace that list, pass `--policy ../policy.json` immediately after `--laravel` for audit and after `--trust-laravel` for build. Supply the complete reviewed [modules and exclude lists](../source-free/#select-extensionless-scripts-and-omit-unused-resources). The same restrictions on file types and known code dependencies apply. Laravel preparation owns the template mappings.
- The trusted step copies discovered files and private metadata into temporary storage. It leaves out project `.env` files, writable storage and bootstrap caches, and passes only the builder's PATH to PHP. It runs the [Blade adapter](https://github.com/nWidart/phpc/blob/main/examples/templates/blade.php) and verifies source and generated PHP hashes during [strict packaging](../source-free/). The copy isolates ordinary framework writes. Application code still has the build user's permissions and can contact services or bake values into output.
- The staged bootstrap loads the original bootstrap from the same directory and registers a [view engine adapter](https://github.com/nWidart/phpc/blob/main/examples/frameworks/laravel/bootstrap/compiled-views.php). Packaged views execute as Zend modules at their original logical paths. Eligible application methods can run natively. Framework-specific HTTP optimizations are unnecessary.
- Rust serves [public assets](../web-builds/#package-public-assets). The default `public/build/manifest.json`, optional version 1 `fonts-manifest.json` and its font stylesheet are readable by Laravel. The JSON files stay private. The audit checks simple literal `@vite` entries, imports and listed outputs against the public inventory. Run the frontend build even for the skeleton's conditional `@vite` directive.

## Runtime state

Use an absolute, private `PHPC_STATE_DIR` per application and environment. The worker can create its last directory. The runtime user must own it and have write and search access. Keep it outside the document root and protect it from untrusted writers. Startup fails before readiness when the key is absent or the state directory is unusable.

| Location under the state directory | Contents |
| --- | --- |
| `storage/` | Shared Laravel storage, logs, file cache and file sessions |
| `releases/<image SHA-256>/` | Package and service manifests, config, route and event cache paths, and compiled view directory |

Workers set `LARAVEL_STORAGE_PATH`, Laravel's five `APP_*_CACHE` paths and `VIEW_COMPILED_PATH`. A changed image gets fresh generated code. Keep the same state directory and existing key across restarts. Remove old release directories only after their workers stop.

phpc never generates a key, migrates a database or switches drivers. The skeleton defaults to database sessions. Provide an existing schema and the configured driver, or explicitly choose a driver suitable for your app. For SQLite set `DB_DATABASE` to an absolute, writable external database path. Keep file uploads and other mutable data external. Public storage symlinks are skipped.

## Tested scope

Verified on macOS arm64 and Debian 12 arm64 with Laravel skeleton 13.11.0, framework 13.46.0 and the full PHP 8.4.29 NTS SDK. A separate read-only Debian container using the base private build served the unmodified skeleton as a non-root user with the executable, `libonig5`, `libsqlite3-0`, `libssl3`, `libxml2` and a writable state mount. Other platforms remain unverified.

Keep the full profile for this example, including OpenSSL, mbstring, ctype, DOM/XML, fileinfo, session, tokenizer, PDO and pdo_sqlite. Check the [runtime profile](../embedded/#runtime-profile) against your dependencies. The [phpc SDK](../sdk/#check-extension-requirements) adds curl and PDO MySQL to the base private build. PDO PostgreSQL requires a different runtime. The tests below use SQLite.

Custom bootstraps that depend on the exact bootstrap filename, providers needing build-time secrets or services, custom Vite paths, dynamic asset references, third-party template engines, generated PHP and arbitrary filesystem reads need separate support or verification. The audit cannot prove every runtime lookup or detect secrets in source literals, generated views and frontend assets. Use production settings with debugging off.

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

---
title: Serve a Composer app
description: Preview an existing project with phpc serve and export the same application as a web executable.
---

From an installed Composer project with `public/index.php`, run

```sh
phpc serve
```

Open the URL printed after the listener and PHP workers are ready. By default this is [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The Rust server starts two PHP workers by default. You can try it even if phpc finds no functions to compile natively.

Use a trusted application with Composer 2 dependencies already installed. The first request runs your front controller. Readiness does not call your application or check external services.

Use the [Laravel guide](../laravel/) for Blade and Vite. To build without installing a local toolchain, use [Docker Compose](../docker/).

## Prepare a fresh checkout

[Install the full SDK and the C toolchain](../../getting-started/install/). Alternatively, [install a matching phpc SDK](../sdk/) or [prepare a source builder](../web-builds/#prepare-the-builder). Composer 2 needs PHP on your PATH. Check the [extension requirements](../sdk/#check-extension-requirements) for your application.

In a trusted checkout with `composer.lock`, install production dependencies and inspect the files phpc will package.

```sh
composer install --no-dev --optimize-autoloader --no-plugins --no-scripts
phpc audit public/index.php
```

Review [packaging blockers](../audit/) and unresolved includes. Prepare any generated files your project needs. Build the frontend before starting the server. Keep secrets and writable data outside the public directory and supply configuration through the runtime environment.

## Preview changes

Run `phpc serve` again after stopping with Ctrl-C. It reuses the compiled executable of an unchanged build and checks for changes at startup. Restart after editing PHP, templates or assets. There is no watcher or live replacement. If the port is busy, use `phpc serve --port 0` and open the URL it prints.

Check a route that uses your database, then check a stylesheet and a form submission. A ready server can still return an application error. See [startup failures](#resolve-startup-failures) for missing dependencies, extensions or assets.

## Export one executable

Choose a fresh destination outside the checkout. For the standard layout, run

```sh
phpc build --web --composer public/index.php -o ../site
../site --port 8080
```

For Laravel, a custom entry or a custom public directory, use the matching command in [Select inputs and export](#select-inputs-and-export).

Copy just `site` to a host with the same OS, CPU architecture and [compatible system libraries](../sdk/#deploy-and-upgrade). Supply the same runtime configuration and external storage. The host can run `./site` without PHP, phpc, Composer or the checkout.

Check [server settings and limits](../../reference/web/) before testing beyond loopback. Keep this experimental server off the public internet.

## Try a first page

In an empty directory with Composer on PATH, create a tiny application.

```sh
mkdir public
printf '%s\n' '{"name":"example/plain"}' > composer.json
composer dump-autoload --no-plugins --no-scripts
cat > public/index.php <<'PHP'
<?php
require __DIR__.'/../vendor/autoload.php';
echo 'Hello from Composer';
PHP
phpc serve --port 8080 --workers 1
```

In another terminal, `curl -i http://127.0.0.1:8080/` should return HTTP 200 and `Hello from Composer`. The server binds to loopback. Use `--port 0` for a free port, or choose 1–65535. Use 1–64 workers (default 2). Preview always passes these settings explicitly, overriding the server environment.

## Preview Laravel

Use the [Laravel layout and runtime configuration](../laravel/). Prepare your dependencies and built frontend first. Review the passive inventory from the application root.

```sh
phpc audit --laravel public/index.php
```

Export your existing application key, session and database settings through your normal environment manager. Use an absolute private state directory outside the project. Its parent must already exist. **Only for trusted code**, allow the builder to boot a disposable copy and compile Blade views.

```sh
: "${APP_KEY:?Export your existing key}"
: "${PHPC_STATE_DIR:?Choose an external state directory}"
phpc serve --trust-laravel
```

The configured skeleton should show the styled welcome page at the printed URL. The trust flag is required again on warm starts. The builder excludes project `.env` files, passes only PATH to Blade preparation and suppresses provider output. Trusted providers still run with your permissions. Check source literals, generated views and JavaScript for embedded secrets. Application responses and logs remain under application control.

Keep the same state and key across restarts. phpc never imports `.env`, changes drivers, runs migrations or generates keys. Existing sessions and storage remain external. Each changed image gets its own generated caches.

## Select inputs and export

Preview uses the closest ancestor with `composer.json`, including the current directory. Paths for `--entry` and `--public-root` are relative to that root. The default entry is `public/index.php` or a lone `index.php`. If both exist, choose one explicitly. By default the entry directory supplies [public assets](../web-builds/#package-public-assets). Use a dedicated, unlinked public directory inside the project. With just `--public-root DIR`, preview selects `DIR/index.php`. Laravel requires the standard layout.

Preview runs the same full-profile `phpc build --web` target used for export. For deployment, choose the matching command below from the project root and a fresh output name.

| Preview | Export |
| --- | --- |
| `phpc serve` | `phpc build --web --composer public/index.php -o ../site` |
| `phpc serve --trust-laravel` | `phpc build --web --trust-laravel -o ../site` |
| `phpc serve --entry front.php --public-root static` | `phpc build --web --public-root static --composer front.php -o ../site` |

The last row uses a custom entry at `front.php` and assets in `static/`. For a root entry substitute `index.php`. Repeat any numeric [embedded settings](../executable/) with `-d name=value` before `--public-root` or the Composer flag. Repeat any [reviewed policy](../audit/) with `--policy FILE` immediately after `--composer` or `--trust-laravel`. Policy paths are relative to the working directory. Supply the same runtime environment, then launch `../site --port 8080 --workers 1`. See [deployment and server controls](../web-builds/#run-the-executable).

## Local cache

The private cache lives under `$XDG_CACHE_HOME/phpc-serve` or `$HOME/.cache/phpc-serve`. Keep it outside the application. Starts for one project serialize during the build. phpc fingerprints the SDK, compiler, web library, build options, Composer lock and discovered files, templates, manifests and public assets. Port, worker count and runtime secrets stay outside the key. A hit checks the executable digest before launching.

Only completed builds with unchanged inputs are published by directory rename. Failed refreshes stop without serving an older image. Interrupted scratch directories are ignored. Stop all previews before removing the cache to reclaim space. Keep the separate runtime state directory intact.

## Resolve startup failures

- **SDK or extension.** Use the matching compiler, archive and runtime. Check [extension requirements](../sdk/#check-extension-requirements). A missing extension or unsupported PDO driver needs a compatible SDK.
- **Dependencies or maps.** Check the reported file or package. phpc reads the installed tree including transitive and installed development packages. With a development install it checks root development requirements and mappings too. Composer owns version resolution. Regenerate maps with `composer dump-autoload -o --no-plugins --no-scripts` in a clean checkout. For development tools that cannot be packaged, prepare a separate production checkout with `composer install --no-dev --classmap-authoritative --no-plugins --no-scripts`. Preview never runs Composer or edits vendor files.
- **Templates or frontend.** Review `phpc audit public/index.php` or the Laravel inventory. Prepare unsupported templates or supply a reviewed policy. For missing Laravel Vite output, run your trusted frontend build (usually `npm run build`) before retrying.
- **State or binding.** Check directory ownership and write access, or try `--port 0` for a port conflict. A failed startup prints no ready URL.

## Reproduce the checks

With the builder configured, run `cargo test --locked --test serve`. The linked test needs both private builder variables. To test Composer and Laravel together, use a freshly prepared [Laravel test skeleton](../laravel/#reproduce-the-comparison) and run from the repository root

```sh
python3 tests/fixtures/web/serve.py "$(command -v phpc)" "$fixture/app"
```

The test uses disposable copies, local file sessions and a temporary application key. It checks cold and warm pages, CSS, interrupted and concurrent builds, invalidation, failed refreshes, port conflicts and Ctrl-C.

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

[Install the full SDK and the C toolchain](../../getting-started/install/). Alternatively, [prepare the builder](#prepare-the-builder) from a matching phpc SDK or from source. Composer 2 needs PHP on your PATH. Check the [extension requirements](../sdk/#check-extension-requirements) for your application.

In a trusted checkout with `composer.lock`, install production dependencies and inspect the files phpc will package.

```sh
composer install --no-dev --optimize-autoloader --no-plugins --no-scripts
phpc audit public/index.php
```

Review [packaging blockers](../audit/) and unresolved includes. Prepare any generated files your project needs. Build the frontend before starting the server. Keep secrets and writable data outside the public directory and supply configuration through the runtime environment.

## Preview changes

Run `phpc serve` again after stopping with Ctrl-C. It reuses the compiled executable of an unchanged build, launches it directly and checks for changes at startup. Restart after editing PHP, templates or assets. There is no watcher or live replacement. If the port is busy, use `phpc serve --port 0` and open the URL it prints.

Check a route that uses your database, then check a stylesheet and a form submission. A ready server can still return an application error. See [startup failures](#resolve-startup-failures) for missing dependencies, extensions or assets.

## Export one executable

`phpc build --web -o ./site` produces one executable. Run `./site` to serve the application over HTTP on `127.0.0.1:8000`.

Choose a fresh destination outside the checkout. For the standard layout, run

```sh
phpc build --web --composer public/index.php -o ../site
../site --port 8080
```

With no entry argument, `phpc build --web` picks `public/index.php` first, then `index.php`. A `composer.json` in the working directory enables Composer discovery. Run from the application root with Composer 2. Install the dependencies the app needs before building.

```sh
composer install --no-dev --optimize-autoloader
phpc build --web -o ../site
../site --host 127.0.0.1 --port 8080
```

The [source-free packaging rules](../audit/) apply. Check discovery warnings, run `phpc audit public/index.php` for packaging blockers and provide any external state or services separately.

For Laravel, a custom entry, a custom public directory or a plain script, use the matching command in [Select inputs and export](#select-inputs-and-export).

Copy just `site` to a host with the same OS, CPU architecture and [compatible system libraries](../sdk/#deploy-and-upgrade). Supply the same runtime configuration and external storage. The host can run `./site` without PHP, phpc, Composer, application source or the checkout.

## Run the executable

Run `./site` with the [executable options](../../reference/web/#executable-options) you need. Read the actual address from stdout. To check a running site, run the second command in another terminal.

```sh
./site --port 8080 --workers 4 --queue 8 --queue-timeout-ms 500
./site healthcheck --port 8080
```

See [readiness and shutdown](../../reference/web/#readiness-and-shutdown) for what the probe requires and reports, and for the response to SIGTERM and Ctrl-C.

For Linux containers, use the [Docker builder and runtime pair](../docker/). It provides the matching SDK, system libraries, writable state setup and binary health check. For other Linux hosts check `ldd ./site` against the [runtime profile](../toolchain/#runtime-profile). Review licenses before redistributing the embedded runtime.

This server is experimental. Use it for local testing and keep it off the public internet. Check [server settings and limits](../../reference/web/) before testing beyond loopback. Terminate TLS separately.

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

In another terminal, `curl -i http://127.0.0.1:8080/` should return HTTP 200 and `Hello from Composer`. Use `--port 0` for a free port. The reference describes [how preview binds and passes these settings](../../reference/web/#preview) and lists the [port and worker ranges](../../reference/web/#executable-options).

## Try a page

To try an export with a plain page, use a fresh directory. This example has no native functions. Zend renders the page and Rust serves its stylesheet.

```sh
mkdir -p target/web-demo
cd target/web-demo
printf '%s\n' '<link rel="stylesheet" href="/app.css"><?php echo "Hello from PHP";' > index.php
printf '%s\n' 'body { color: teal }' > app.css
phpc build --web -o ./site
./site
```

Wait for `Listening on http://127.0.0.1:8000`. Open [the page](http://127.0.0.1:8000/hello) or use another terminal to check both responses.

```sh
curl -i http://127.0.0.1:8000/hello
curl -i 'http://127.0.0.1:8000/app.css?v=1'
```

Expect HTTP 200 for both requests, `Hello from PHP` in the HTML and a `text/css` response containing the rule above. Stop with Ctrl-C. Copy just `site` to another directory or a compatible host and repeat. Use a fresh output name for each build.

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

For an export, review the inventory with `phpc audit --laravel public/index.php` and prepare Blade with `phpc build --web --trust-laravel -o ../site`. Only the second command boots the application.

## Select inputs and export

Preview uses the closest ancestor with `composer.json`, including the current directory. Paths for `--entry` and `--public-root` are relative to that root. The default entry is `public/index.php` or a lone `index.php`. If both exist, choose one explicitly. By default the entry directory supplies [public assets](#package-public-assets). Use a dedicated, unlinked public directory inside the project. With just `--public-root DIR`, preview selects `DIR/index.php`. Laravel requires the standard layout.

Preview runs the same full-profile `phpc build --web` target used for export. For deployment, choose the matching command below from the project root and a fresh output name.

| Preview | Export |
| --- | --- |
| `phpc serve` | `phpc build --web --composer public/index.php -o ../site` |
| `phpc serve --trust-laravel` | `phpc build --web --trust-laravel -o ../site` |
| `phpc serve --entry front.php --public-root static` | `phpc build --web --public-root static --composer front.php -o ../site` |

The last row uses a custom entry at `front.php` and assets in `static/`. For a root entry substitute `index.php`. Repeat any numeric [embedded settings](../executable/) with `-d name=value` before `--public-root` or the Composer flag. Repeat any [reviewed policy](../audit/) with `--policy FILE` immediately after `--composer` or `--trust-laravel`. Policy paths are relative to the working directory. Supply the same runtime environment, then launch `../site --port 8080 --workers 1`. See [deployment and server controls](#run-the-executable).

With an explicit entry, use `--composer` to discover dependencies. For a plain script, list extra PHP modules relative to the entry's directory. These examples show independent builds.

```sh
phpc build --web --composer public/front.php -o ../app
phpc build --web --auto-extensions index.php lib/helper.php -o ../demo
```

### Build option order

Build options follow the embedded CLI order. Place [`--binary-budget=BYTES`](../module-storage/#limit-the-final-executable-size) and any `--raw-modules=TRACE` immediately after `--web`. Without a budget, `--raw-modules` can force all modules raw. Next come [extension selection](../executable/#select-extensions-per-application) (`--auto-extensions` and optional repeated `--extension NAME`), then supported `-d name=value` settings, then optional `--public-root DIR` for Composer applications, then `--composer` or `--trust-laravel` with an optional `--policy FILE` when needed. Put `-o FILE` last. Omitting `--auto-extensions` links the full SDK profile. Ordinary CLI executables keep forwarding all arguments, including `serve`, to the script.

## Package public assets

Run your frontend build before invoking phpc. The directory containing the chosen entry is the default document root. For Composer builds, `--public-root DIR` selects a different asset directory and virtual `DOCUMENT_ROOT` inside the project. For example, `public/build/assets/app-B7f5a.js` becomes `/build/assets/app-B7f5a.js` when the entry is `public/index.php`. **Use a dedicated public directory.** With a top-level `index.php`, the project root is scanned. Keep secrets and writable files outside it.

- The compiler walks this directory recursively and packages CSS, JavaScript (`.js`, `.mjs`), images (PNG, JPEG, GIF, SVG, WebP, AVIF, ICO) and fonts (WOFF, WOFF2, TTF, OTF). Rebuild to change these bytes. Only `build --web` performs this scan.
- Hidden paths, symbolic links, source maps, PHP files, credentials such as `auth.json`, and application or writable directories such as `vendor`, `node_modules`, `storage` and `uploads` are skipped. See the [complete selection rules](https://github.com/nWidart/phpc/blob/main/src/embedded/web/assets.rs). These rules cannot identify secrets inside JavaScript or other public content.
- A linked entry or document root, hard-linked asset or path collision fails the build. Public names must be distinct even after ASCII case folding and cannot shadow a private resource or PHP module.
- Public assets and private Vite manifests follow the [strict resource check](../audit/#audit-and-build). Any `<?` byte pair fails the build, including an XML declaration in an SVG or an incidental match in a font.
- PHP can read Vite metadata from `build/manifest.json`, `build/.vite/manifest.json`, `.vite/manifest.json` and `dist/.vite/manifest.json` relative to the document root. For example, use `file_get_contents(__DIR__.'/build/manifest.json')` in the front controller. These JSON files stay private. The public asset manifest is separate from PHP's virtual filesystem.

See [routing](../../reference/web/#routing-and-limits) for how the server matches a request to a packaged asset and which requests reach PHP.

## Prepare the builder

[Download and verify the matching phpc SDK](../sdk/) for macOS arm64 or Linux amd64/arm64. The packaged compiler finds its own runtime. Then [try a page](#try-a-page).

For development from source, build the [embedded PHP 8.4.29 NTS toolchain](../toolchain/#build-the-toolchain-once) for your target and export `PHPC_EMBED_RUNTIME` as shown there. Use a current v2 SDK. Add `--web` to the builder for curl and PDO MySQL. From the same phpc checkout, build the compiler and Rust server library together.

```sh
cargo build --release --locked
cargo build --manifest-path server/Cargo.toml --release --locked
export PHPC_SERVER_LIB="$PWD/server/target/release/libphpc_server_v1.a"
export PATH="$PWD/target/release:$PHPC_EMBED_RUNTIME/bin:$PATH"
```

These settings are for the private build machine. If `PHPC_SERVER_LIB` is unset, phpc looks for `libphpc_server_v1.a` directly inside `PHPC_EMBED_RUNTIME`. Rebuild the archive when updating phpc.

## Local cache

The private cache lives under `$XDG_CACHE_HOME/phpc-serve` or `$HOME/.cache/phpc-serve`. Keep it outside the application. Starts for one project serialize during the build. phpc fingerprints the SDK, compiler, web library, build options, Composer lock and discovered files, templates, manifests and public assets. Changed build inputs invalidate the cache. Port, worker count and runtime secrets stay outside the key. A hit checks the executable digest before launching.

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

## Reproduce the HTTP checks

From the checkout root with the [builder environment](#prepare-the-builder), Python 3 and Composer 2, run

```sh
cargo test --locked --test web -- --nocapture
cargo test --locked --test embedded embedded_cli_runs_in_process
```

The [HTTP test](https://github.com/nWidart/phpc/blob/main/tests/fixtures/web/verify.py) records stock PHP responses on loopback, builds a plain page and a Composer front controller, moves the executables and removes the application trees. It runs them with an empty PATH. It compares response status, selected headers and exact bodies, checks reuse with one worker and concurrent execution with two, traces native execution and overflow fallback, and kills a worker after a write to check recovery without replay. It checks static responses during a blocked PHP request, private Vite reads and missing paths. Corrupting either an unused module or a public stylesheet must fail startup before readiness. The linked tests skip when `PHPC_EMBED_RUNTIME` is unset.

The pool checks ran with embedded PHP on macOS arm64 and with the C test worker on Debian 12 arm64. Earlier single-worker checks also served the relocated Composer executable as a non-root user in a read-only Debian container with no PHP or Composer installed. Linux x86-64, a clean macOS installation, musl and other targets remain unverified for web builds.

---
title: Serve a compiled PHP application
---

`phpc build --web -o ./site` produces one executable. Run `./site` to serve the application over HTTP on `127.0.0.1:8000`. The destination needs compatible system libraries. It needs no PHP installation, Composer, application source or phpc.

This is experimental. Use it for local testing. Rust serves packaged public assets directly. Two PHP workers handle application requests by default. For a Laravel application, use the [Laravel web build](../laravel-web/). Terminate TLS separately.

## Prepare the builder

[Download and verify the matching phpc SDK](../sdk/) for macOS arm64 or Linux amd64/arm64. The packaged compiler finds its own runtime. Then [try a page](#try-a-page).

For development from source, build the [embedded PHP 8.4.29 NTS toolchain](../embedded/#build-the-toolchain-once) for your target and export `PHPC_EMBED_RUNTIME` as shown there. Use a current v2 SDK. Add `--web` to the builder for curl and PDO MySQL. From the same phpc checkout, build the compiler and Rust server library together.

```sh
cargo build --release --locked
cargo build --manifest-path server/Cargo.toml --release --locked
export PHPC_SERVER_LIB="$PWD/server/target/release/libphpc_server_v1.a"
export PATH="$PWD/target/release:$PHPC_EMBED_RUNTIME/bin:$PATH"
```

These settings are for the private build machine. If `PHPC_SERVER_LIB` is unset, phpc looks for `libphpc_server_v1.a` directly inside `PHPC_EMBED_RUNTIME`. Rebuild the archive when updating phpc.

## Try a page

Use a fresh directory. This example has no native functions. Zend renders the page and Rust serves its stylesheet.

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

## Build an existing application

For a local preview, [run `phpc serve`](../preview/) from an installed Composer application. It reuses unchanged builds and launches the compiled executable directly.

For Laravel, [review the inventory and prepare Blade](../laravel-web/) with `phpc audit --laravel public/index.php` and `phpc build --web --trust-laravel -o ../site`. Only the second command boots the application.

Run from the application root with Composer 2. Install the dependencies the app needs before building.

```sh
composer install --no-dev --optimize-autoloader
phpc build --web -o ../site
../site --host 127.0.0.1 --port 8080
```

With no entry argument, phpc picks `public/index.php` first, then `index.php`. A `composer.json` in the working directory enables Composer discovery. The [source-free packaging rules](../source-free/) apply. Check discovery warnings, run `phpc audit public/index.php` for packaging blockers and provide any external state or services separately.

With an explicit entry, use `--composer` to discover dependencies. For a plain script, list extra PHP modules relative to the entry's directory. These examples show independent builds.

```sh
phpc build --web --composer public/front.php -o ../app
phpc build --web --auto-extensions index.php lib/helper.php -o ../demo
```

Build options follow the embedded CLI order. Place [`--binary-budget=BYTES`](../embedded/#limit-the-final-executable-size) and any `--raw-modules=TRACE` immediately after `--web`. Without a budget, `--raw-modules` can force all modules raw. Next come [extension selection](../embedded/#select-extensions-per-application) (`--auto-extensions` and optional repeated `--extension NAME`), then supported `-d name=value` settings, then optional `--public-root DIR` for Composer applications, then `--composer` or `--trust-laravel` with an optional `--policy FILE` when needed. Put `-o FILE` last. Omitting `--auto-extensions` links the full SDK profile. Ordinary CLI executables keep forwarding all arguments, including `serve`, to the script.

## Package public assets

Run your frontend build before invoking phpc. The directory containing the chosen entry is the default document root. For Composer builds, `--public-root DIR` selects a different asset directory and virtual `DOCUMENT_ROOT` inside the project. For example, `public/build/assets/app-B7f5a.js` becomes `/build/assets/app-B7f5a.js` when the entry is `public/index.php`. **Use a dedicated public directory.** With a top-level `index.php`, the project root is scanned. Keep secrets and writable files outside it.

- The compiler walks this directory recursively and packages CSS, JavaScript (`.js`, `.mjs`), images (PNG, JPEG, GIF, SVG, WebP, AVIF, ICO) and fonts (WOFF, WOFF2, TTF, OTF). Rebuild to change these bytes. Only `build --web` performs this scan.
- Hidden paths, symbolic links, source maps, PHP files, credentials such as `auth.json`, and application or writable directories such as `vendor`, `node_modules`, `storage` and `uploads` are skipped. See the [complete selection rules](https://github.com/nWidart/phpc/blob/main/src/embedded/web/assets.rs). These rules cannot identify secrets inside JavaScript or other public content.
- A linked entry or document root, hard-linked asset or path collision fails the build. Public names must be distinct even after ASCII case folding and cannot shadow a private resource or PHP module.
- Public assets and private Vite manifests follow the [strict resource check](../source-free/#audit-and-build). Any `<?` byte pair fails the build, including an XML declaration in an SVG or an incidental match in a font.
- PHP can read Vite metadata from `build/manifest.json`, `build/.vite/manifest.json`, `.vite/manifest.json` and `dist/.vite/manifest.json` relative to the document root. For example, use `file_get_contents(__DIR__.'/build/manifest.json')` in the front controller. These JSON files stay private. The public asset manifest is separate from PHP's virtual filesystem.

Rust handles exact, case-sensitive `GET` and `HEAD` hits even while PHP is busy. It ignores the query and decodes the path once, so spaces can be written as `%20`. It never resolves traversal segments, collapses slashes or treats encoded separators as directories. A static response carries the media type, byte length and `X-Content-Type-Options: nosniff`. A `HEAD` response has the same length and no body.

Other methods and unmatched paths, including missing images and dotted routes such as `/report.v2`, go to the configured entry. The application decides when to return 404. The server never looks for a file in its launch directory or chooses another PHP script from the URL.

## Run the executable

| Flag | Environment | Default |
| --- | --- | --- |
| `--host IP` | `PHPC_HOST` | `127.0.0.1` |
| `--port PORT` | `PORT` | `8000` |
| `--workers N` | `PHPC_WORKERS` | 2 |
| `--trusted-proxy IP` | — | No trusted peer |
| `--max-requests N` | — | Unlimited |
| `--queue N` | — | 16 |
| `--timeout-ms N` | — | 30000 |
| `--queue-timeout-ms N` | — | Connection timeout |
| `--drain-timeout-ms N` | — | 5000 |

Flags take precedence over the environment. Use a numeric IPv4 or IPv6 address and a port from 0 to 65535. Port 0 asks the OS for a free port. Choose 1–64 workers and 0–1024 extra queue slots. Each process has its own PHP runtime and memory usage. Timeouts take positive integer milliseconds. The startup deadline covers the entire pool. The connection deadline starts at accept and includes time spent in the queue.

A positive `--max-requests` retires each worker after that many complete responses. Web executables strip forwarding headers before PHP. For a single trusted peer, set `--trusted-proxy` and [configure the proxy](../web-operations/) to supply the public origin and client address. Workers need a writable system temporary directory for multipart uploads.

Read the actual address from stdout. Binding or worker startup failures exit with a diagnostic on stderr before announcing readiness. To check a running site, use the same executable, user, host and actual port. For example, run the second command in another terminal.

```sh
./site --port 8080 --workers 4 --queue 8 --queue-timeout-ms 500
./site healthcheck --port 8080
```

The probe exits zero when the listener and all workers are ready. Busy workers count as ready. A worker awaiting replacement makes the probe fail, even while other workers can serve traffic. The probe uses a private Unix socket, requires no HTTP client and never calls application code. The app still owns `/healthcheck`.

SIGTERM and Ctrl-C stop the listener and health checks. Waiting requests receive 503. Active responses have up to the drain timeout to finish, subject to their own deadlines. The supervisor kills and reaps remaining workers before exiting.

For Linux containers, use the [Docker builder and runtime pair](../docker-builds/). It provides the matching SDK, system libraries, writable state setup and binary health check. For other Linux hosts check `ldd ./site` against the [runtime profile](../embedded/#runtime-profile). Review licenses before redistributing the embedded runtime.

## Request handling and limits

The [Rust supervisor](https://github.com/nWidart/phpc/blob/main/server/README.md) owns the only TCP listener. It starts the same executable for each [PHP worker](../embedded/#internal-web-worker) with a separate inherited Unix socket. Readiness includes PHP startup and image verification. Each process handles one request at a time. PHP request startup and shutdown run for every exchange, including an ordinary `exit`. A failed process is reaped and replaced in the background. The supervisor never resends a dispatched request, even when no response has reached the client.

For a Composer entry at `public/index.php`, `SCRIPT_FILENAME` is `/__phpc__/public/index.php` and `SCRIPT_NAME` is `/index.php`. `REQUEST_URI` keeps the original escapes and query. The worker derives `PATH_INFO` and `PHP_SELF` from the decoded public path. All dynamic requests execute that same entry.

The listener serves one HTTP/1.1 request per connection. For dynamic requests the admission limit is the worker count plus the queue size. Waiting requests get the next available worker in order. A full pool and queue or an expired wait produces 503 before dispatch. A worker buffers up to 8 MiB of decoded request body before entering PHP and streams up to 64 MiB of response data. Before headers, a failed exchange can yield 502 and a dispatch timeout can yield 504. During streaming, either failure closes the connection without a successful final chunk. See the [failure behavior](https://github.com/nWidart/phpc/blob/main/server/README.md#capacity-and-failure-behavior) for details.

## Reproduce the HTTP checks

From the checkout root with the builder environment above, Python 3 and Composer 2, run

```sh
cargo test --locked --test web -- --nocapture
cargo test --locked --test embedded embedded_cli_runs_in_process
```

The [HTTP test](https://github.com/nWidart/phpc/blob/main/tests/fixtures/web/verify.py) records stock PHP responses on loopback, builds a plain page and a Composer front controller, moves the executables and removes the application trees. It runs them with an empty PATH. It compares response status, selected headers and exact bodies, checks reuse with one worker and concurrent execution with two, traces native execution and overflow fallback, and kills a worker after a write to check recovery without replay. It checks static responses during a blocked PHP request, private Vite reads and missing paths. Corrupting either an unused module or a public stylesheet must fail startup before readiness. The linked tests skip when `PHPC_EMBED_RUNTIME` is unset.

The pool checks ran with embedded PHP on macOS arm64 and with the C test worker on Debian 12 arm64. Earlier single-worker checks also served the relocated Composer executable as a non-root user in a read-only Debian container with no PHP or Composer installed. Linux x86-64, a clean macOS installation, musl and other targets remain unverified for web builds.

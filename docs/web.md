# Serve a compiled PHP application

`phpc build --web -o ./site` produces one executable. Run `./site` to serve the application over HTTP on `127.0.0.1:8000`. The destination needs compatible system libraries. It needs no PHP installation, Composer, application source or phpc.

This is experimental. Use it for local testing. The server handles one application request at a time and sends every path to PHP. There is no TLS, static file handler or general Laravel deployment support yet.

## Prepare the builder

[Download and verify the matching web SDK](web-sdk.md) for macOS arm64 or Linux amd64/arm64. Set `PHPC_EMBED_RUNTIME`, put its `bin` on PATH and unset `PHPC_SERVER_LIB`. Then [try a page](#try-a-page).

For development from source, build the [embedded PHP 8.4.29 NTS toolchain](embedded.md#build-the-toolchain-once) for your target and export `PHPC_EMBED_RUNTIME` as shown there. Use a current v2 SDK. Add `--web` to the builder for curl and PDO MySQL. From the same phpc checkout, build the compiler and Rust server library together.

```sh
cargo build --release --locked
cargo build --manifest-path server/Cargo.toml --release --locked
export PHPC_SERVER_LIB="$PWD/server/target/release/libphpc_server_v1.a"
export PATH="$PWD/target/release:$PHPC_EMBED_RUNTIME/bin:$PATH"
```

These settings are for the private build machine. If `PHPC_SERVER_LIB` is unset, phpc looks for `libphpc_server_v1.a` directly inside `PHPC_EMBED_RUNTIME`. Rebuild the archive when updating phpc.

## Try a page

Use a fresh directory. This example has no native functions. Zend executes its compiled PHP module on each request.

```sh
mkdir -p target/web-demo
cd target/web-demo
printf '%s\n' '<?php echo "Hello from PHP";' > index.php
phpc build --web -o ./site
./site
```

Wait for `Listening on http://127.0.0.1:8000`. In another terminal run `curl -i http://127.0.0.1:8000/hello`. Expect HTTP 200 and `Hello from PHP`. Stop with Ctrl-C. Copy just `site` to another directory or a compatible host and repeat. Use a fresh output name for each build.

## Build an existing application

Run from the application root with Composer 2. Install the dependencies the app needs before building.

```sh
composer install --no-dev --optimize-autoloader
phpc build --web -o ../site
../site --host 127.0.0.1 --port 8080
```

With no entry argument, phpc picks `public/index.php` first, then `index.php`. A `composer.json` in the working directory enables Composer discovery. The [source-free packaging rules](source-free.md) apply. Check discovery warnings, run `phpc audit public/index.php` for packaging blockers and provide any external state or services separately.

With an explicit entry, use `--composer` to discover dependencies. For a plain script, list extra PHP modules relative to the entry's directory. These examples show independent builds.

```sh
phpc build --web --composer public/front.php -o ../app
phpc build --web --auto-extensions index.php lib/helper.php -o ../demo
```

Build options follow the embedded CLI order. Use `--raw-modules[=TRACE]` immediately after `--web`, then [extension selection](embedded.md#select-extensions-per-application) (`--auto-extensions` and optional repeated `--extension NAME`), then supported `-d name=value` settings, then `--composer [--policy FILE]` when needed. Put `-o FILE` last. Omitting `--auto-extensions` links the full SDK profile. Ordinary CLI executables keep forwarding all arguments, including `serve`, to the script.

## Run the executable

| Flag | Environment | Default |
| --- | --- | --- |
| `--host IP` | `PHPC_HOST` | `127.0.0.1` |
| `--port PORT` | `PORT` | `8000` |

Flags take precedence over the environment. Use a numeric IPv4 or IPv6 address and a port from 0 to 65535. Port 0 asks the OS for a free port. Read the actual address from stdout. Binding or worker startup failures exit with a diagnostic on stderr before announcing readiness. SIGINT and SIGTERM stop the listener and reap the worker, interrupting active requests.

For a **Linux** build, check `ldd ./site` on your own output. For the plain page above, rebuild on Debian 12 with `phpc build --web --auto-extensions -o ./site` in a fresh directory containing just `index.php`. Mount only the executable into a matching container. Bind to all interfaces inside the container and publish only to loopback on the host.

```sh
docker run --rm --read-only --user 65534:65534 \
  -v "$PWD/site:/site:ro" -p 127.0.0.1:8080:8080 \
  -e PHPC_HOST=0.0.0.0 -e PORT=8080 debian:bookworm /site
```

Build on the same OS and architecture as the runtime. Other extension sets can require additional [system libraries and data](embedded.md#runtime-profile). Review licenses before redistributing the embedded runtime.

## Request handling and limits

The [Rust supervisor](../server/README.md) owns the only TCP listener. It starts the same executable as one private [PHP worker](embedded.md#internal-web-worker) over an inherited Unix socket. Readiness includes PHP startup and image verification. PHP request startup and shutdown run for every exchange. An ordinary `exit` ends the request. If the worker dies, the supervisor discards it and starts another on the next request. It never retries a request that could already have written data.

For a Composer entry at `public/index.php`, `SCRIPT_FILENAME` is `/__phpc__/public/index.php` and `SCRIPT_NAME` is `/index.php`. `REQUEST_URI` keeps the original escapes and query. The worker derives `PATH_INFO` and `PHP_SELF` from the decoded public path. A URL never selects another file.

The listener serves one HTTP/1.1 request per connection. A busy worker gives 503. The worker buffers up to 8 MiB of decoded request body before entering PHP and streams up to 64 MiB of response data. The startup and connection deadlines are each 30 seconds. A failed worker can yield 502 before headers or a closed connection during streaming. See the [failure behavior](../server/README.md#capacity-and-failure-behavior) for details.

## Reproduce the HTTP checks

From the checkout root with the builder environment above, Python 3 and Composer 2, run

```sh
cargo test --locked --test web -- --nocapture
cargo test --locked --test embedded embedded_cli_runs_in_process
```

The [HTTP test](../tests/fixtures/web/verify.py) records stock PHP responses on loopback, builds a plain page and a Composer front controller, moves the executables and removes the application trees. It runs them with an empty PATH. It compares response status, selected headers and exact bodies, checks one worker PID across requests, traces native execution and overflow fallback, and kills a worker after a write to check recovery without replay. It also corrupts an unused module to verify that startup fails before readiness. The linked tests skip when `PHPC_EMBED_RUNTIME` is unset.

These checks passed on macOS arm64 and Debian 12 arm64 with glibc. A read-only Debian container also served the relocated Composer executable as a non-root user with no PHP or Composer installed. Linux x86-64, a clean macOS installation, musl and other targets remain unverified for web builds.

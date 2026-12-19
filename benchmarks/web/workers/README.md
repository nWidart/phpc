# Persistent web workers: harness

This page describes a harness, not a report. No timing from it has been published. A quiet run controlled by the coordinator will produce the first report as a separate page.

The [runner](run.py) builds one Symfony application twice with `phpc build --web`. The fresh executable uses `public/index.php` and boots the kernel for every request. The persistent executable uses [the Symfony entry](../../../examples/workers/symfony.php) as `public/worker.php` and boots once per worker through [`phpc_handle_request()`](https://nwidart.github.io/phpc/guides/persistent-workers/). It then checks that both return the same bytes before it times anything.

## Fixture

The [app](app/) uses Symfony 7.4 FrameworkBundle, Runtime and HttpKernel pinned by its [lock file](app/composer.lock). It declares its routes and services in code, renders errors as JSON and keeps cache, logs and file sessions in a private state directory per server. Composer plugins stay disabled. The runner writes `vendor/autoload_runtime.php` from the runtime's own template and removes eight unused vendor files with PHP-like tags that strict web packaging refuses to classify.

| Request | Checks |
|---|---|
| `GET /halls/3?x=1` with a cookie, then `/halls/4` and `HEAD /halls/5` | Query, cookies and a `kernel.reset` service start fresh every time |
| `POST /echo` with a form and a multipart upload, `PUT /echo` | Body, parsed fields and uploaded file |
| `GET /halls/abc`, `/fail` | 404 and 409 JSON from the exception listener |
| `GET /away` | Redirect |
| `GET /session` twice with the returned cookie | Native file sessions persist for one client |

## Run it

Use the [phpc SDK](https://nwidart.github.io/phpc/guides/sdk/), Composer 2, Python 3.9+ and a release `phpc` with the server library. Run from the repository root. Pick a new output directory and a sample path outside the repository.

```sh
cargo build --release --locked --bin phpc
cargo build --manifest-path server/Cargo.toml --release --locked
export PHPC_SERVER_LIB="$PWD/server/target/release/libphpc_server_v1.a"
out=$(mktemp -d)/workers
python3 benchmarks/web/workers/run.py build "$out" --phpc target/release/phpc
python3 benchmarks/web/workers/run.py verify "$out" --rounds 25
python3 benchmarks/web/workers/run.py measure "$out" --samples "$HOME/phpc-workers.json" --workers 1 8
```

`verify` starts both executables with one worker each and sends the sequence above `--rounds` times to each. Every response must match byte for byte, excluding `Date` and with session IDs masked. The fixture kernel logs each construction. The fresh executable must boot once per request. The persistent executable must boot once, plus once after each `/session` request: Symfony's native session storage changes `session.*` settings, so the worker [retires that lifecycle](https://nwidart.github.io/phpc/guides/persistent-workers/#what-the-worker-checks) after the response.

`measure` starts each executable with `--workers` processes and runs two closed-loop clients per worker (`--clients`) against `GET /halls/3`. Each client opens a new connection per request, as the phpc listener serves one request per connection. After `--warmup` seconds it records every request for `--seconds`, timing from connect to the last body byte. It prints requests/s, p50, p95 and the worst latency and writes every sample with the host, CPU count and load average to the `--samples` file. Failed requests are counted, never timed.

## Compare with PHP-FPM

Serve the built `app/public/index.php` from the output directory with PHP-FPM behind a proxy, using the same environment as the runner's `Server` class and the same PHP build. Pass its base URL to both commands. `verify` then also compares status, `Content-Type`, `Location`, `X-Echo` and body with the fresh executable. `measure` times it with the same clients, independent of `--workers`, so size its pool to match.

```sh
python3 benchmarks/web/workers/run.py verify "$out" --external fpm=http://127.0.0.1:8080
python3 benchmarks/web/workers/run.py measure "$out" --samples "$HOME/phpc-workers.json" --external fpm=http://127.0.0.1:8080
```

The [PHP-FPM study](../fpm.md) describes a matching Docker, Nginx and FPM setup.

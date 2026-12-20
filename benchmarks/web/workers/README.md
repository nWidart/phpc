# Persistent web workers: harness

This page describes a harness, not a report. Each measured run is a separate dated report:

- [20 December 2026](2026-12-20.md): with 8 workers, a persistent Symfony worker served 18,393 requests/s against 16,787 for PHP-FPM with OPcache behind nginx, and 1,149 for fresh phpc processes. Laravel workers served 3.2 to 11 times as many requests as fresh processes.

The [runner](run.py) builds one Symfony or Laravel application twice with `phpc build --web`. The Symfony steps follow. See [Laravel](#laravel) for the differences. The fresh executable uses `public/index.php` and boots the kernel for every request. The persistent executable uses [the Symfony entry](../../../examples/workers/symfony.php) as `public/worker.php` and boots once per worker through [`phpc_handle_request()`](https://nwidart.github.io/phpc/guides/persistent-workers/). It then checks that both return the same bytes before it times anything.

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

`verify` starts both executables with one worker each and sends the sequence above `--rounds` times to each. Every response must match byte for byte, excluding `Date` and with session IDs masked. The fixture kernel logs each construction. The fresh executable must boot once per request. The persistent executable must boot once. The entry [lists the `session.*` settings](https://nwidart.github.io/phpc/guides/persistent-workers/#listed-settings) that Symfony's native session storage sets, so session requests keep the worker.

`measure` starts each executable with `--workers` processes and runs two closed-loop clients per worker (`--clients`) against `GET /halls/3`. Each client opens a new connection per request, as the phpc listener serves one request per connection. After `--warmup` seconds it records every request for `--seconds`, timing from connect to the last body byte. It prints requests/s, p50, p95 and the worst latency and writes every sample with the host, CPU count and load average to the `--samples` file. Failed requests and connection errors are counted by reason and never timed, and the first response body or error of each reason is printed and stored. Every request uses a new TCP connection, and macOS keeps each closed connection in TIME_WAIT for 30 seconds, so `measure` waits `--pause` seconds (default 35) before each server. Without the pause, a run after a fast one can run out of local ports. Treat a run with connection errors as invalid. If a client process does not report within two minutes after its run, `measure` stops with an error.

## Laravel

`build --framework laravel` creates the `laravel/laravel` v13.11.0 skeleton with Composer scripts disabled, installs the repository's [Laravel lock file](../../../examples/frameworks/laravel/composer.lock) (Laravel 13.46), removes the welcome view and copies the [fixture](laravel/) over it. It then builds `public/index.php` and [the Laravel entry](../../../examples/workers/laravel.php) as `public/worker.php` with `--trust-laravel`. `verify` and `measure` detect a Laravel build. To use only the Composer cache, set `COMPOSER_DISABLE_NETWORK=1`.

```sh
python3 benchmarks/web/workers/run.py build "$out" --framework laravel --phpc target/release/phpc
python3 benchmarks/web/workers/run.py verify "$out" --rounds 10
```

Each server gets its own state directory and SQLite database with one user and a sessions table. `verify` runs the sequence twice, once with database sessions and once with file sessions. The requests come from two clients, `a` and `b`, each with its own cookie jar, and from anonymous requests. A POST sends the CSRF token from the client's last `/form` response.

| Request | Checks |
|---|---|
| `/visit` from `a`, `b`, then `a` | Session counters stay per client |
| `POST /form` invalid, then `/form` from `b` and twice from `a` | Validation errors and old input reach only `a`, once |
| `POST /form` valid, `/state` from `b`, `/form` from `a` | Flash data reaches only `a` |
| `POST /form` with JSON | 422 JSON errors |
| `POST /login` from `a`, `/state` from `b` and `a` | Only `a` is authenticated |
| `/cookie` from `b`, `/state` from `a` and `b` | A queued cookie goes only to `b` |
| `/share` from `a`, `/page` from `b` | View shared data and URL defaults do not reach `b` |
| `/missing`, `/denied`, `/fail` as HTML and JSON | 404, 403 and 500 pages |
| `POST /upload` from `a` | Multipart field and file |
| `HEAD /state` | Empty body |
| `/locale`, then `/state` | `App::setLocale()` changes configuration, so the worker retires and the next request uses the default locale |
| `/transaction`, then `/user` | An open transaction retires the worker and is rolled back |
| `POST /logout`, then `/state` from `a` | The session is invalidated |

Every response must match byte for byte, excluding `Date`. Cookie values and expiry times and the CSRF token in forms are masked: Laravel encrypts each cookie with a random IV. The fixture's service provider logs each boot. The fresh executable must boot once per request. The persistent executable must boot once, plus once after each `/locale` and `/transaction` request. `measure` sends `GET /state` without cookies against file sessions. `--external` is not supported for Laravel.

## Compare with PHP-FPM

Serve the built `app/public/index.php` from the output directory with PHP-FPM behind a proxy, using the same environment as the runner's `Server` class and the same PHP build. Pass its base URL to both commands. `verify` then also compares status, `Content-Type`, `Location`, `X-Echo` and body with the fresh executable, ignoring header order. `measure` times it with the same clients, independent of `--workers`, so size its pool to match. Do not let the proxy keep more FastCGI connections alive than the pool has processes: a request queued behind an idle kept-alive connection never completes. Close each client connection after its response (nginx `keepalive_timeout 0`), as the phpc listener does, and connect the proxy to PHP-FPM through a Unix socket. Otherwise the client side or the proxy holds the TIME_WAIT sockets and runs out of ports at a few thousand requests per second.

```sh
python3 benchmarks/web/workers/run.py verify "$out" --external fpm=http://127.0.0.1:8080
python3 benchmarks/web/workers/run.py measure "$out" --samples "$HOME/phpc-workers.json" --external fpm=http://127.0.0.1:8080
```

The [PHP-FPM study](../fpm.md) describes a matching Docker, Nginx and FPM setup.

---
title: HTTP server
description: Listener and worker defaults, HTTP limits, routing, readiness and shutdown behavior.
---

[Preview](../../guides/web/) and [export](../../guides/web/#export-one-executable) use the same Rust listener and embedded PHP runtime. The listener speaks cleartext HTTP/1.1 and handles one request per connection. Each worker handles one dynamic request at a time with a fresh PHP request lifecycle.

## Preview

`phpc serve` finds the closest ancestor with `composer.json`, starting in the current directory. It binds to loopback and passes its own port and worker count regardless of server environment variables. Only `--port` and `--workers` from the table below apply to preview.

`--entry` and `--public-root` resolve from the project root. Preview requires an explicit choice when both `public/index.php` and `index.php` exist. With only `--public-root DIR` it uses `DIR/index.php`. An export with no entry prefers `public/index.php`.

The [preview cache](https://github.com/nWidart/phpc/blob/main/docs/serve.md#local-cache) holds executables under `$XDG_CACHE_HOME/phpc-serve` or `$HOME/.cache/phpc-serve`. Changed build inputs invalidate the cache. A failed rebuild stops startup.

## Executable options

Command-line flags override the environment. Timeouts use positive integer milliseconds.

| Flag | Environment | Default | Meaning |
| --- | --- | --- | --- |
| `--host IP` | `PHPC_HOST` | `127.0.0.1` | Numeric IPv4 or IPv6 address |
| `--port PORT` | `PORT` | 8000 | 0 selects a free port, otherwise 1–65535 |
| `--workers N` | `PHPC_WORKERS` | 2 | 1–64 PHP processes |
| `--queue N` | — | 16 | 0–1024 extra waiting requests |
| `--timeout-ms N` | — | 30000 | Connection deadline from accept, including queue time |
| `--queue-timeout-ms N` | — | Connection timeout | Maximum wait for a worker |
| `--drain-timeout-ms N` | — | 5000 | Shutdown grace period |
| `--max-requests N` | — | Unlimited | Retire each worker after N completed exchanges |
| `--trusted-proxy IP` | — | None | One trusted peer for forwarded origin and client address |

The listener strips forwarding headers before PHP. A trusted proxy must supply a single valid `X-Forwarded-Host`, `X-Forwarded-Proto` and `X-Forwarded-For`. Missing or malformed values from that peer cause HTTP 400. See [proxy configuration](https://github.com/nWidart/phpc/blob/main/docs/web-operations.md#establish-the-public-origin).

## Routing and limits

Rust serves exact `GET` and `HEAD` matches for packaged CSS, JavaScript, images and fonts. The entry directory is the default public root. [Asset selection](https://github.com/nWidart/phpc/blob/main/docs/web.md#package-public-assets) excludes hidden paths, symlinks, PHP files and uploads. Vite manifests stay private. All other requests go to the same PHP entry, including missing assets. The app decides which routes return 404.

Dynamic requests buffer up to 8 MiB of decoded input and stream up to 64 MiB of output. PHP upload and POST limits also apply. Workers need writable temporary space.

| Outcome | Behavior |
| --- | --- |
| Queue full or wait expired | 503 before dispatch |
| Worker failure or timeout before headers | Possible 502 or 504 respectively |
| Failure during streaming | Connection closes with an incomplete response |

The supervisor replaces failed workers and never retries a dispatched request. A failed response may follow a completed database write.

## Readiness and shutdown

For `./site --port 8080`, the matching probe is `./site healthcheck --port 8080`. It uses a private Unix socket and requires the same executable, user, host and actual port. Exit status zero means the listener and all workers are ready. Busy workers count as ready. The probe never runs the application. The app owns the `/healthcheck` URL.

On SIGTERM or Ctrl-C, the listener stops accepting requests. Waiting requests receive 503. Active responses have until the earlier of the connection and drain deadlines to finish.

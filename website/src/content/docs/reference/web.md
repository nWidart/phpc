---
title: HTTP server
description: Listener and worker defaults, HTTP limits, routing, readiness and shutdown behavior.
---

[Preview](../../guides/web/) and [export](../../guides/web/#export-one-executable) use the same Rust listener and embedded PHP runtime. The listener speaks cleartext HTTP/1.1 and handles one request per connection. Each worker handles one dynamic request at a time with a fresh PHP request lifecycle.

## Preview

`phpc serve` binds to loopback and passes its own port and worker count regardless of server environment variables. Only `--port` and `--workers` from the table below apply to preview.

The guide covers how preview [selects the project root, entry and public root](../../guides/web/#choose-the-entry-and-public-directory) and how the [preview cache](../../guides/web/#local-cache) works.

## Executable options

Command-line flags override the environment. Timeouts use positive integer milliseconds. The startup deadline covers the entire pool.

| Flag | Environment | Default | Meaning |
| --- | --- | --- | --- |
| `--host IP` | `PHPC_HOST` | `127.0.0.1` | Numeric IPv4 or IPv6 address |
| `--port PORT` | `PORT` | `8000` | 0 asks the OS for a free port, otherwise 1–65535 |
| `--workers N` | `PHPC_WORKERS` | 2 | 1–64 PHP processes |
| `--queue N` | — | 16 | 0–1024 extra waiting requests |
| `--timeout-ms N` | — | 30000 | Connection deadline from accept, including queue time |
| `--queue-timeout-ms N` | — | Connection timeout | Maximum wait for a worker |
| `--drain-timeout-ms N` | — | 5000 | Shutdown grace period |
| `--max-requests N` | — | Unlimited | A positive N retires each worker after N completed exchanges |
| `--trusted-proxy IP` | — | None | One trusted peer for forwarded origin and client address |

Each worker process has its own PHP runtime and memory usage.

The listener strips forwarding headers before PHP. For a single trusted peer, set `--trusted-proxy` and [configure the proxy](../../guides/web-operations/#establish-the-public-origin) to supply the public origin and client address. That peer must supply a single valid `X-Forwarded-Host`, `X-Forwarded-Proto` and `X-Forwarded-For`. Missing or malformed values from that peer cause HTTP 400.

The guide shows how to [run the executable](../../guides/web/#run-the-executable) and deploy it.

## Request handling

The [Rust supervisor](https://github.com/nWidart/phpc/blob/main/server/README.md) owns the only TCP listener. It starts the same executable for each [PHP worker](../../explanation/embedded-runtime/#internal-web-worker) with a separate inherited Unix socket. PHP request startup and shutdown run for every exchange, including an ordinary `exit`. An entry that calls `phpc_handle_request()` opts in to [persistent workers](../../guides/persistent-workers/) instead. A failed process is reaped and replaced in the background. The supervisor never resends a dispatched request, even when no response has reached the client. A failed response may follow a completed database write.

For a Composer entry at `public/index.php`, `SCRIPT_FILENAME` is `/__phpc__/public/index.php` and `SCRIPT_NAME` is `/index.php`. `REQUEST_URI` keeps the original escapes and query. The worker derives `PATH_INFO` and `PHP_SELF` from the decoded public path. All dynamic requests execute that same entry.

## Routing and limits

Rust serves exact, case-sensitive `GET` and `HEAD` matches for [packaged public assets](../../guides/web/#package-public-assets) directly, even while PHP is busy. It ignores the query and decodes the path once, so spaces can be written as `%20`. It never resolves traversal segments, collapses slashes or treats encoded separators as directories. A static response carries the media type, byte length and `X-Content-Type-Options: nosniff`. A `HEAD` response has the same length and no body.

Other methods and unmatched paths, including missing images and dotted routes such as `/report.v2`, go to the configured entry. The application decides when to return 404. The server never looks for a file in its launch directory or chooses another PHP script from the URL.

For dynamic requests the admission limit is the worker count plus the queue size. Waiting requests get the next available worker in order. A worker buffers up to 8 MiB of decoded request body before entering PHP and streams up to 64 MiB of response data. PHP upload and POST limits also apply. Workers need a writable system temporary directory for multipart uploads.

| Outcome | Behavior |
| --- | --- |
| Full pool and queue, or wait expired | 503 before dispatch |
| Worker failure or dispatch timeout before headers | Possible 502 or 504 respectively |
| Failure or timeout during streaming | Connection closes with an incomplete response, without a successful final chunk |

See the [failure behavior](https://github.com/nWidart/phpc/blob/main/server/README.md#capacity-and-failure-behavior) for details.

## Readiness and shutdown

Readiness includes PHP startup and image verification. Binding or worker startup failures exit with a diagnostic on stderr before announcing readiness.

For `./site --port 8080`, the matching probe is `./site healthcheck --port 8080`. It uses a private Unix socket and requires no HTTP client. It requires the same executable, user, host and actual port. Exit status zero means the listener and all workers are ready. Busy workers count as ready. A worker awaiting replacement makes the probe fail, even while other workers can serve traffic. The probe never runs the application. The app owns the `/healthcheck` URL.

On SIGTERM or Ctrl-C, the listener stops accepting requests and health checks stop. Waiting requests receive 503. Active responses have until the earlier of the connection and drain deadlines to finish. The supervisor kills and reaps remaining workers before exiting.

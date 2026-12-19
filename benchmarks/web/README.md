# Compiled web server over loopback HTTP

**Result:** On a page that prices 20,000 order lines, one phpc web worker served 10,050 requests/s vs 2,763 for the PHP built-in server and 899 for FrankenPHP. Native code made the difference. On a light 64-line page, phpc and the built-in server tied at one worker: 14,379 vs 14,269 requests/s. Rust served the stylesheet at 16,545 requests/s vs 12,088. With eight workers all three servers hit the limit of the Python load generator, near 16,000 to 19,000 requests/s.\
**Setup:** Apple M3 Max, 16 logical CPUs, macOS 27.2.1 arm64. `phpc build --web` at `b94f892` with web SDK v0.1.0. Homebrew PHP 8.4.29 NTS `php -S` with OPcache. FrankenPHP 1.14.2. Measured 18 December 2026 on a busy host.\
**Status:** Current.

This is the first measurement of the [web executable](https://nwidart.github.io/phpc/guides/web/#export-one-executable) and its worker pool. Each request opens a new loopback TCP connection, as the phpc listener serves one request per connection. There is no TLS, proxy, database or framework.

## Results

Requests per second, pass C. The pass D column repeats the same run a minute later. Every client keeps one request in flight. Each worker count uses two clients per worker. All 792,000 timed requests across both passes passed.

| Workers | Route | phpc | `php -S` | FrankenPHP | Pass D: phpc / `php -S` / FrankenPHP |
|---:|---|---:|---:|---:|---|
| 1 | 20,000 lines | 10,050 | 2,763 | 899 | 9,447 / 2,669 / 840 |
| 1 | 64 lines | 14,379 | 14,269 | 9,132 | 12,716 / 10,692 / 8,394 |
| 1 | Stylesheet | 16,545 | 12,088 | 7,786 | 17,794 / 13,763 / 8,029 |
| 2 | 20,000 lines | 15,847 | 7,595 | 1,732 | 15,259 / 7,680 / 1,711 |
| 2 | 64 lines | 19,201 | 18,261 | 11,357 | 18,545 / 19,568 / 10,913 |
| 2 | Stylesheet | 22,183 | 18,773 | 9,093 | 16,950 / 12,615 / 10,625 |
| 8 | 20,000 lines | 18,705 | 13,829 | 6,418 | 17,697 / 15,250 / 6,215 |
| 8 | 64 lines | 17,721 | 16,056 | 15,680 | 18,308 / 15,032 / 13,023 |
| 8 | Stylesheet | 19,740 | 15,340 | 14,447 | 19,081 / 15,781 / 12,725 |

Individual request latency in µs, pass C. Each time runs from connect to the last body byte.

| Workers | Route | Server | p50 | p95 | p99 | Max |
|---:|---|---|---:|---:|---:|---:|
| 1 | 20,000 lines | phpc | 162 | 326 | 458 | 4,361 |
| 1 | 20,000 lines | `php -S` | 685 | 828 | 926 | 39,253 |
| 1 | 20,000 lines | FrankenPHP | 2,230 | 2,411 | 2,622 | 12,109 |
| 1 | 64 lines | phpc | 117 | 227 | 307 | 2,447 |
| 1 | 64 lines | `php -S` | 113 | 189 | 276 | 22,423 |
| 1 | 64 lines | FrankenPHP | 200 | 296 | 429 | 986 |
| 1 | Stylesheet | phpc | 99 | 214 | 316 | 1,857 |
| 1 | Stylesheet | `php -S` | 137 | 215 | 288 | 29,480 |
| 1 | Stylesheet | FrankenPHP | 236 | 345 | 491 | 6,916 |
| 8 | 20,000 lines | phpc | 767 | 961 | 1,166 | 54,646 |
| 8 | 20,000 lines | `php -S` | 953 | 1,374 | 2,071 | 111,793 |
| 8 | 20,000 lines | FrankenPHP | 2,159 | 2,613 | 3,462 | 183,895 |

## What the numbers say

- **Native code pays off when the page does work.** One phpc worker served the 20,000-line page 3.5–3.6× as fast as the built-in server in both passes. The native loop replaces about 0.5 ms of PHP per request.
- **Per-request overhead is similar.** On the 64-line page phpc and `php -S` tied at one worker. Both stayed within 10% at two workers. The embedded worker runs a full PHP request startup and shutdown for every exchange and loads its bytecode images without a shared OPcache.
- **Rust serves public assets faster.** The stylesheet never reaches a PHP worker. phpc served it 37% faster than `php -S` at one worker in pass C.
- **The load generator set the eight-worker ceiling.** On the 64-line page phpc and `php -S` peaked at two workers and slowed at eight. Sixteen Python client processes plus the servers shared the busy host. Do not read the eight-worker rows as server limits.
- **FrankenPHP was slowest on the compute page.** This static ZTS build spent 2.2 ms per 20,000-line request, about three times stock PHP. A separate check showed OPcache enabled with the script cached. Its CLI also ran the [checkout batch](../frankenphp.md) slower than stock PHP. This page does not investigate the cause.

## Setup

| Server | Build | Settings |
|---|---|---|
| phpc | `phpc build --web` at `b94f892`, 25,076,184 bytes, full SDK extension profile | `--workers N --queue 64`, empty PATH |
| `php -S` | Homebrew PHP 8.4.29 NTS CLI built-in server | `-n`, OPcache on, JIT off, `file_update_protection=0`, `-q`, `PHP_CLI_SERVER_WORKERS=N` for N > 1 |
| FrankenPHP | 1.14.2 static macOS build from the [checkout page](../frankenphp.md#reproduce-from-the-project-root-on-macos-arm64), Caddy 2.11.9, ZTS | Caddyfile with `num_threads N` and `php_server` rooted at the fixture |

The web SDK came from the [Web SDK workflow](https://github.com/nWidart/phpc/actions/runs/50399621112) at `9628000`. Its tree is identical to `b94f892`. The checksum was verified before use. The built-in server is a development tool. It is the closest stock PHP baseline that serves HTTP without extra software.

The [fixture](app/index.php) declares two typed functions. `orderTotal` loops over the requested number of lines and calls `lineTotal`, which phpc inlines into one native function. `/quote` prices 64 lines. `/quote?lines=20000` prices 20,000. Both return JSON. [app.css](app/app.css) is a 2,702-byte stylesheet.

The [runner](run.py) starts the three servers for each worker count and sends 25 untimed requests per client to each route. It then runs eight rounds. Each round starts all clients together and sends 250 sequential requests per client. Server order rotates and reverses between rounds. Throughput divides all requests by the summed round wall times. Each request opens a new connection with `Connection: close`, checks status and the exact body, and closes. Chunked and fixed-length responses are both decoded. Any mismatch counts as a failure and fails the run.

Before timing, the runner starts a separate one-worker phpc server with `PHPC_TRACE=1`. It requires both dynamic routes and the stylesheet to match and exactly two `phpc_native_1 native` lines, one per dynamic request. Load averaged 6.63 at the start of pass C and 11.12 at its end. Pass D ended at 10.26. Other processes, including a Docker virtual machine, shared the host. Two earlier passes in the same session, before the 20,000-line route was added, gave similar results for the light page and the stylesheet.

## Reproduce

Install the [web SDK](https://nwidart.github.io/phpc/guides/sdk/) for macOS arm64 and build the FrankenPHP static binary from the [checkout page](../frankenphp.md#reproduce-from-the-project-root-on-macos-arm64). Set `frankenphp` to that binary. Run from the repository root.

```sh
set -e
export PHPC_EMBED_RUNTIME=/path/to/phpc-web-sdk-v0.1.0-aarch64-apple-darwin
unset PHPC_SERVER_LIB
export PATH="$PHPC_EMBED_RUNTIME/bin:$PATH"
out=$(mktemp -d)
cp -R benchmarks/web/app "$out/app"
(cd "$out/app" && phpc build --web -o ../site)
python3 benchmarks/web/run.py "$out/site" --php "$(command -v php)" \
  --frankenphp "$frankenphp" > "$out/web.json"
```

Put a PHP 8.4 CLI with the OPcache extension first on PATH, or pass it with `--php`. Omit `--frankenphp` to compare only phpc and the built-in server. Check `failed`, `preflight` and every `failures` count before using the results. Defaults are 1, 2 and 8 workers, eight rounds and 250 requests per client per round.

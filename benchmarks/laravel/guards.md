# Authenticated worker profiles and session guard lifetime

**Result:** With eight workers, the standalone build went from 7,390 to 15,375 requests/s over six alternating pairs. The gain came from keeping request costs stable as workers aged: on the previous build median handling grew from 253.0 to 723.4 µs over 3,600 requests. In a shorter run the guarded VM reached 16,098 requests/s vs 9,889 for stock PHP.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0.\
**Status:** Current.

The result depends on how often the application creates and forgets guards and how long each worker lives.

## What was getting slower

Laravel's session driver registers a callback that calls `setRequest` on its guard whenever the application replaces the current request. The container keeps a strong reference to that target. Clearing the manager and the cached driver still leaves the callback and its guard alive. The fixture creates a guard on 17 of every 18 requests and rebinds the request twice per request. At 3,600 measured requests after one warmup scenario, the previous build still called 3,418 callbacks on the second rebind.

The [optional guards specialization](https://nwidart.github.io/phpc/guides/composer-builds/#session-guard-lifetime) changes only the built-in session guard registration. On the optimized build the second rebind had two callbacks, with at most three on either rebind. A callback for a discarded guard removes itself at the next rebind. Objects still owned by application code keep receiving updates. The worker continues to reset both authentication caches. Authorization, CSRF, encryption and session persistence all run as before.

### Single-worker diagnostics

The [profiler](auth_profile.py) instruments temporary copies of reusable builds. It records server stages and times only the callback loop inside request rebinding. It excludes waiting for the initial request line and writes diagnostic data outside the measured interval. These are medians in µs for the first and last 180 requests of a 3,600-request profile. The callback loop is included in handling. Medians do not add.

| Stage | Previous first | Previous last | Guards first | Guards last |
|---|---:|---:|---:|---:|
| Read and create | 8.0 | 6.7 | 5.6 | 7.6 |
| Handle | 253.0 | 723.4 | 202.2 | 221.7 |
| ↳ Request callbacks | 20.8 | 509.5 | 2.1 | 2.4 |
| Terminate | 44.5 | 42.7 | 41.1 | 43.4 |
| Reset | 1.4 | 1.3 | 1.3 | 1.5 |
| Serialize | 4.7 | 4.4 | 4.3 | 4.6 |
| Write | 6.7 | 7.7 | 6.0 | 6.3 |
| **Total** | **319.7** | **784.2** | **260.2** | **283.2** |

On the optimized build median total time was 239 µs for identity checks, 260–261 µs for successful logins, 268 µs for a protected response, 285 µs for logout, 222 µs for rejected CSRF, 249 µs for unauthenticated access and 276 µs for a handled conflict. These are diagnostic samples on a shared machine.

### Memory and retained objects

PHP-reported allocated bytes grew by 5,581,616 on the previous build and 571,720 with guards over 3,600 requests. Both ended with 804 array sessions. In a separate 18,000-request run with guards, the callback count stayed bounded at three. The private array store grew from 5 to 4,004 sessions and PHP usage grew by 2,819,400 bytes. A diagnostic control emptied only that disposable store after each complete 18-request scenario, when all of its clients retire. Growth fell to 2,536 bytes. This measures `memory_get_usage()` at two points, excluding unused allocator capacity and native allocations. Never empty a shared or production session store this way.

The [live guard test](check_guards.php) keeps seven guard instances across resets and verifies ordered callbacks, two named session guards, a custom driver, a separate refresh target and the independent driver cache. Its ordinary output matched stock Laravel. `PHPC_CHECK_WEAK=1` additionally requires collection and removal of one unowned guard. That assertion failed on the previous build and passed with guards alone and with the full option set. Separate checks rejected modified AuthManager and SessionGuard sources. A VM trace confirmed both classes and Container loaded as compiled modules.

## Standalone throughput

On macOS arm64 with 16 logical CPUs, PHP 8.4.29 NTS and Laravel 13.46.0, the [external driver](auth_load.py) ran the [authenticated scenario](lifecycle.md#authenticated-requests-from-separate-processes) against two standalone executables. Both used the same compiler options except for `guards`. Each sample launched eight PHP workers with eight independent Python clients and one request outstanding per client. After a warmup scenario, each client ran 200 scenarios. Latencies include local transport and validation. Startup and instrumentation are excluded. Both builds passed all checks across 345,600 timed requests. One-minute load moved from 15.23 to 18.71.

| Build | Requests/s | First p50 | Last p50 | Full p50 | p95 | p99 | Max | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Previous VM | 7,390 | 537 µs | 1,715 µs | 1,006 µs | 1,771 µs | 2,259 µs | 13.39 ms | 3,828 |
| VM with guards | 15,375 | 506 µs | 498 µs | 503 µs | 628 µs | 754 µs | 7.22 ms | 175 |

Throughput divides all requests by summed wall time. Percentiles are medians of the six run percentiles. First and last use 10 complete scenarios per worker at each end. Maxima and stall counts cover all requests. The candidate won all six pairs.

A separate **shorter** stock comparison used 100 scenarios per client and four pairs. All 115,200 requests passed. The guarded VM achieved 16,098 requests/s versus 9,889 for stock PHP with `-n`. Median run p95 was 585 versus 1,085 µs. The load moved from 18.71 to 17.89. The two comparisons differ in worker age. These tests use known user IDs, in-memory providers and array sessions. They exclude password verification, database I/O and network distance.

## Reproduce

Use the [framework setup prerequisites](../../examples/frameworks/README.md). Run from the repository root with the same PHP version for compilation and diagnostics.

```sh
cargo build --release --locked
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
bench=benchmarks/laravel
cp "$bench/auth.php" "$bench/memory_owner.php" "$bench/memory_session.php" "$app/"
flags=actions,session,cookies,history,transients,routes,wire
for variant in before after; do
  opts=$flags
  if [ "$variant" = after ]; then opts="$opts,guards"; fi
  target/release/phpc build --composer --laravel-http="$opts" "$app/auth.php" "$out/$variant"
  target/release/phpc standalone --composer-vm --laravel-http="$opts" "$app/auth.php" "$out/$variant-vm"
done
mv "$app" "$out/stock"

export APP_KEY="$(php -n -r 'echo "base64:",base64_encode(random_bytes(32));')"
PHPC_STATE_DIR="$out/state-stock" php -n "$bench/check_guards.php" "$out/stock" > "$out/stock.txt"
PHPC_STATE_DIR="$out/state-after" php -n -d extension="$out/after/native.so" \
  "$bench/check_guards.php" "$out/after/app" > "$out/after.txt"
cmp "$out/stock.txt" "$out/after.txt"
PHPC_CHECK_WEAK=1 PHPC_STATE_DIR="$out/state-weak" php -n -d extension="$out/after/native.so" \
  "$bench/check_guards.php" "$out/after/app"

python3 "$bench/auth_profile.py" "$out/before" "$out/after" > "$out/profile.json"
python3 "$bench/auth_profile.py" --cycles 1000 "$out/after" > "$out/long.json"
python3 "$bench/auth_profile.py" --cycles 1000 --clear-sessions "$out/after" > "$out/control.json"
python3 "$bench/auth_load.py" --baseline-vm "$out/before-vm" "$out/after-vm" \
  --cycles 200 --rounds 6 > "$out/matched.json"
python3 "$bench/auth_load.py" "$out/stock/auth.php" "$out/after-vm" > "$out/stock.json"
```

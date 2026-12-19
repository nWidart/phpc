# Laravel worker startup, replacement and authentication

**Result:** Coordinated extraction cut an eight-worker launch into an empty directory from 2,611 ms to 2,360 ms at the median. Rotating one worker per round kept 29,967 requests/s vs 33,411 with all eight kept. On authenticated requests the standalone VM handled 10,073 requests/s vs 8,795 for stock PHP.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0. Previous launcher from `31b41fb`.\
**Status:** Current.

All runs used local inherited TCP connections, array sessions and in-memory cache. Each experiment measures a different workload. Only compare results within an experiment.

## Concurrent startup

Previously eight processes starting together could each expand the same archive and run from different copies. The [launcher](../../src/launcher.rs) now coordinates publication of each missing runtime, project and extension. The [cache rules](https://nwidart.github.io/phpc/guides/executable/#macos-launcher) still require independent verification on every hit. A separate cold trace showed one publication and seven verified hits for each tree. The writable OPcache directory keeps its independent lock.

The [launch driver](launch.py) ran four alternating pairs with the previous launcher from `31b41fb` and the coordinated build. Both packaged the same pool fixture and options. Each pair used an empty private directory per build, then a second pool sharing that directory. The timer includes launching eight processes and completing 40 validated warmup requests per process. Each launch also checked 20 further returning requests per worker outside that timer. VM and native dispatch were checked after both launches. All runs passed. One-minute load moved from 9.86 to 23.66. File and OS caches outside the application directory remained live.

| Launch | Previous median | Coordinated median | Paired median saving | Wins |
|---|---:|---:|---:|---:|
| Empty directory | 2,611 ms | 2,360 ms | 232 ms | 4/4 |
| Populated directory | 655 ms | 605 ms | 75 ms | 4/4 |

Cold samples in ms were 2,813 / 2,639 / 2,582 / 2,516 before and 2,653 / 2,404 / 2,315 / 2,287 after. With four observations the nearest-rank p95 is the maximum. The warm path still performs the same file checks. Treat the observed warm difference as provisional. Separate cold launches reached 9.57 s on the previous build and 8.03 s on the coordinated build. One slow previous launch spent more than eight seconds inside the child interval. The paired results support a modest improvement. Slow first launches remain possible.

## Replacing one worker

`Pool::recycle(index, command)` closes admission to one slot, drains accepted work and reaps the process before launching its replacement. Other slots remain available. Concurrent admission on the retiring slot returns `WouldBlock`. A conflicting recycle or submission can also prevent recycling from starting. Tickets from the old generation retain their own responses. A failed drain or spawn leaves the slot closed until an explicit retry. The pool never replays requests. Successful spawn alone does not establish application readiness.

The [Rust driver](../../examples/pool/main.rs) rotates a different slot at the start of each of eight rounds. A single client owns that slot and validates a fresh quote before returning to work. Peers draw from a shared budget of 16,000 fresh requests per round. Wall time includes replacement and the readiness quote. Latency and request counts exclude the eight probes. The ordinary fresh control assigns a fixed 2,000 requests per worker. **Only fresh clients move.** A process-local session disappears when the process exits. Stateful recycling needs durable storage or explicit session retirement.

| Eight workers, two outstanding each | Requests/s | p50 | p95 | p99 | Max | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|
| Rotate one per round | 29,967 | 407 µs | 825 µs | 1,311 µs | 10.24 ms | 392 |
| Keep all eight | 33,411 | 404 µs | 694 µs | 1,058 µs | 11.82 ms | 211 |

Both runs passed all 128,000 requests. Replacement through readiness took 140–319 ms. Every new worker served at least 1,076 measured requests in its replacement round. This was one run per scheduling policy, rotation first. One-minute load rose from 21.32 to 25.81. The difference includes both scheduling and replacement costs.

## Authenticated requests from separate processes

These measurements predate the optional [session guard lifetime optimization](guards.md).

The [worker](auth.php) uses Laravel's session guard with an in-memory user provider. The [scenario](auth.py) alternates two logged-in users and a guest over 18 requests, including a crossed CSRF token, protected routes, a controller failure, logout, a stale cookie and recovery. Each client checks identity, visit count, session rotation, status, body and fresh encrypted cookies. CSRF validation is enabled. Removing any one of the session flush, guard reset, `auth.driver` eviction or scoped-instance reset caused a check to fail.

The [load generator](auth_load.py) uses eight separate Python processes, each connected directly to a persistent PHP worker. Each owns one connection and has one request outstanding. It bypasses the Rust scheduler to measure the worker with an external client. Four alternating pairs used a fresh pool each time, one untimed scenario, a start barrier and 100 timed scenarios per client. Timing includes client encoding, transport, response parsing and checks. Each sample starts with the earliest client and ends with the slowest. Throughput divides total requests by summed wall time. Latencies are medians of the four per-run percentiles. The maximum and stall counts cover all requests. One-minute load moved from 32.82 to 33.15.

| Runtime | Requests/s | p50 | p95 | p99 | Max | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|
| Stock PHP -n | 8,795 | 841 µs | 1,224 µs | 1,639 µs | 13.04 ms | 697 |
| Standalone VM | 10,073 | 751 µs | 1,154 µs | 1,525 µs | 11.68 ms | 243 |

All 115,200 timed requests passed, including expected errors. Standalone won all four pairs. These results exclude database access, password verification, remember-me cookies, session migration, arbitrary application singletons and concurrent use of the same session. Python and PHP share the host. The fixture authenticates by known ID for testing and must never be exposed as a login service.

## Reproduce

Follow the [pool setup](pool.md#reproduce) to create the standalone pool executable, release driver and moved fixture. Supply a previous standalone executable of the same pool workload for the launch comparison.

```sh
python3 benchmarks/laravel/launch.py "$previous" "$out/standalone" > "$out/launch.json"
export APP_KEY="$(php -n -r 'echo "base64:",base64_encode(random_bytes(32));')"
for mode in recycle fresh; do
  target/release/examples/pool "$out/standalone" "$mode" 8 2 0 2000 8 > "$out/$mode.json"
done

cp -R "$out/original" "$out/auth-project"
cp benchmarks/laravel/auth.php benchmarks/laravel/memory_owner.php benchmarks/laravel/memory_session.php "$out/auth-project/"
target/release/phpc standalone --composer-vm \
  --laravel-http=actions,session,cookies,history,transients,routes,wire \
  "$out/auth-project/auth.php" "$out/auth"
mv "$out/auth-project" "$out/stock"
python3 benchmarks/laravel/auth.py "$out/stock/auth.php" "$out/auth"
python3 benchmarks/laravel/auth_load.py "$out/stock/auth.php" "$out/auth" > "$out/auth.json"
```

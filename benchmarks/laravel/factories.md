# Fresh middleware on authenticated requests

**Result:** The [factories option](https://nwidart.github.io/phpc/guides/composer-builds/#fresh-middleware-factories) reduced middleware resolution time in all six paired profiles, for example 22.53 to 20.46 µs during dispatch. With eight workers the standalone executable handled 16,212 authenticated requests/s vs 15,575 for the [guard-enabled baseline](guards.md). Single-worker profiles showed no consistent improvement in total request time.\
**Setup:** Shared macOS arm64 host, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0.\
**Status:** Current.

The candidate won six of eight pairs. Expect the result to depend on middleware, hooks and host load.

## What changed

Laravel resolves middleware while handling a request and again when terminating it. Even a middleware without a terminate method can trigger application code on resolution. The compiler retains those calls. For eligible classes it checks the live container and creates a fresh object directly. The initial prototype checked many PHP properties before rejecting classes with constructors. Moving the class check first reduced the overhead for those misses.

Three consecutive guest identity requests produced identical traces on reusable and standalone builds. Six classes hit five times each, first at termination and then during both phases on the remaining requests. They were ValidatePathEncoding, InvokeDeferredCallbacks, TrustProxies, ValidatePostSize, TrimStrings and ConvertEmptyStringsToNull.

The [factory probe](check_factories.php) exercises independent objects and default properties, callback matching by class, parent and interface, a late class alias, before hooks, bindings, parameter overrides, extenders, shared and scoped instances, and termination order. A hook installed after dispatch must already run at termination. Stock and staged output matched with the option alone and in combination with the other options below. Both traced 51 RouteLayer and six OuterLayer hits. The [authenticated scenario](lifecycle.md#authenticated-requests-from-separate-processes) also passed on stock and standalone.

## Where time went

The [profiler](auth_profile.py) times the standard pipeline and kernel middleware `make` calls on temporary reusable copies. Dispatch includes the pipeline container lookup. Each row is in µs per request. The first two columns are medians of six run medians. Paired savings use the median of within-pair differences. Each run measured 100 complete 18-request scenarios after one warmup scenario. Build order alternated.

| Stage | Baseline | Factories | Paired saving | Faster pairs |
|---|---:|---:|---:|---:|
| Dispatch resolution | 22.53 | 20.46 | 1.83 | 6/6 |
| Termination resolution | 20.36 | 18.72 | 1.61 | 6/6 |
| Entire termination | 42.89 | 41.33 | 1.25 | 5/6 |
| Total server time | 267.15 | 263.39 | −0.52 | 3/6 |

Both builds made 13–15 measured dispatch calls and 14–15 termination calls per request. Timing overhead affects the instrumented requests. Resolution is included in the containing stage. Medians do not add. The single-worker profiles show no consistent improvement in overall request time. The profiler rejects builds with the optional lazy pipeline because they have additional dispatch sites.

## Standalone throughput and latency

PHP 8.4.29 NTS, Laravel 13.46.0, 16 logical CPUs. One-minute load moved from 11.10 to 13.77. Eight independent clients each ran one warmup scenario and 100 measured scenarios per process. The baseline uses the same options as the guarded build in [guards.md](guards.md), but that page ran 200 scenarios per client in a separate run and measured 15,375 requests/s. Compare the two rows below with each other, not with that page. Eight alternating pairs completed 230,400 measured requests with zero failures. Each worker had one outstanding request. No tracing or profiling was active.

| Standalone | Requests/s | p50 | p95 | p99 | Maximum | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 15,575 | 500 µs | 624 µs | 768 µs | 9.55 ms | 49 |
| Factories | 16,212 | 476 µs | 582 µs | 693 µs | 6.07 ms | 48 |

Throughput divides requests by summed run time. Percentiles are medians of per-run percentiles. Maxima and stall counts span all samples. This includes local transport and response checks, excludes startup, and uses in-memory users and array sessions. The results do not estimate password verification, database access or remote network costs. The Go and Rust quote workers run a different workload.

## Reproduce

Use the [framework setup prerequisites](../../examples/frameworks/README.md) and run from the root of the repository.

```sh
set -eu
cargo build --release --locked
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
bench=benchmarks/laravel
cp "$bench/auth.php" "$bench/memory_owner.php" "$bench/memory_session.php" "$app/"
flags=actions,session,cookies,history,transients,routes,wire,guards
for build in before after; do
  opts=$flags
  if [ "$build" = after ]; then opts="$opts,factories"; fi
  target/release/phpc build --composer --laravel-http="$opts" "$app/auth.php" "$out/$build"
  target/release/phpc standalone --composer-vm --laravel-http="$opts" "$app/auth.php" "$out/$build-vm"
done
mv "$app" "$out/stock"

export APP_KEY="$(php -n -r 'echo "base64:",base64_encode(random_bytes(32));')"
PHPC_STATE_DIR="$out/state-stock" php -n "$bench/check_factories.php" "$out/stock" > "$out/stock.txt"
PHPC_STATE_DIR="$out/state-after" PHPC_FACTORY_TRACE=1 php -n -d extension="$out/after/native.so" \
  "$bench/check_factories.php" "$out/after/app" > "$out/after.txt" 2> "$out/trace"
cmp "$out/stock.txt" "$out/after.txt"
test "$(grep -cx 'phpc_factory RouteLayer' "$out/trace")" = 51
test "$(grep -cx 'phpc_factory OuterLayer' "$out/trace")" = 6
python3 "$bench/auth.py" "$out/stock/auth.php" "$out/after-vm"
for i in 1 2 3 4 5 6; do
  if [ $((i % 2)) -eq 1 ]; then set -- before after; else set -- after before; fi
  python3 "$bench/auth_profile.py" --middleware --cycles 100 "$out/$1" "$out/$2" > "$out/p$i.json"
done
python3 "$bench/auth_load.py" --baseline-vm "$out/before-vm" "$out/after-vm" \
  --workers 8 --cycles 100 --rounds 8 > "$out/matched.json"
```

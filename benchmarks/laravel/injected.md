# Injected middleware and route gathering

**Result:** The [optional compiler changes](https://nwidart.github.io/phpc/guides/composer-builds/#injected-middleware-and-route-gathering) reduced middleware construction and priority sorting costs: total server time fell from 274.40 to 247.55 µs per request. In the final eight-worker comparison, throughput rose from 14,975 to 15,424 requests/s. The median run p99 got worse, rising from 800 to 895 µs.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0.\
**Status:** Current.

The worker results varied substantially by run.

## Why these paths matter

Laravel gathers the middleware list once for dispatch and again during termination. On a route with `['web', 'auth']`, the authentication alias expands after SubstituteBindings. An interface priority moves Authenticate ahead of SubstituteBindings. The previous native resolver handed that case back to Laravel, which moved a single middleware and restarted the sort. The new helper handles this order directly. For plain web routes the old helper already handled the list.

Middleware instances are also resolved twice. A constructor that just stores existing services can run with the current instances once the compiler has verified the implementation and the live container conditions. This avoids repeating the normal resolution steps. A missing, changed or invalid service can require the full container path. The compiler does not reuse middleware objects.

## Single-worker profiles

The [profiler](auth_profile.py) used disposable copies of reusable builds. Each of four balanced rounds measured 100 complete 18-request scenarios per variant after one warmup scenario. The figures are medians of the four run medians in µs. Each gather figure covers both calls on the named request. The remaining rows cover the entire mix, including failures, CSRF, login and logout. Timing the individual calls adds overhead. Nested measurements overlap and medians do not add.

| Stage | Baseline | Injected | Gather | Both |
|---|---:|---:|---:|---:|
| Gather on /who 200 | 1.98 | 2.00 | 1.96 | 1.96 |
| Gather on /private 200 | 21.04 | 20.73 | 2.10 | 2.17 |
| Gather on /private 401 | 20.76 | 20.38 | 2.13 | 2.16 |
| Dispatch resolution | 21.17 | 16.60 | 20.54 | 16.56 |
| Termination resolution | 19.06 | 15.29 | 18.67 | 15.21 |
| Entire termination | 42.27 | 38.92 | 33.69 | 30.73 |
| Total server time | 274.40 | 262.20 | 251.80 | 247.55 |

The combined build improved both resolution phases and total server time in all four rounds. All builds gathered twice per request, with 13–15 measured middleware resolutions during dispatch and 14–15 at termination.

These routes use closures. A separate controller experiment compared two builds with both options, before and after the shortcut for empty controller exclusions. A plain controller method with no class or method attributes was gathered 10,000 times per run. Each list was checked against a closure route with the same middleware. Over six alternating pairs the median run mean went from 2.39 to 1.71 µs for web and 2.41 to 1.75 µs for web plus auth. The shortcut preserves the class hierarchy and method reflection queries.

## External client measurements

On macOS arm64 with 16 logical CPUs and PHP 8.4.29 NTS, the [loopback driver](auth_load.py) ran eight independent clients with one outstanding request per worker, 100 scenarios per client and eight alternating pairs per comparison. Each comparison validated 230,400 timed requests without failures. The previous VM included both guards and constructorless factories. All variants used array sessions and in-memory users. Startup, real credential verification, database I/O and network distance are excluded.

| Final comparison | Requests/s | p50 | p95 | p99 | Maximum | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|
| Previous VM | 14,975 | 507 µs | 635 µs | 800 µs | 9.03 ms | 160 |
| Both options | 15,424 | 487 µs | 636 µs | 895 µs | 11.37 ms | 139 |

Throughput is total requests divided by summed wall time. Percentiles are medians of per-run percentiles. Maxima and stall counts span all runs. The candidate won four pairs. One-minute host load rose from 18.95 to 27.80. In an earlier comparison before the controller-only change, throughput rose from 15,136 to 15,788 requests/s with seven wins and p99 fell from 778 to 759 µs. Load rose from 21.21 to 24.57. The authenticated closure routes never use that controller change. Neither comparison establishes a reliable tail-latency improvement.

## Correctness and reproduction

[Construction checks](check_injected.php) cover fresh objects, replacement of dependency instances and aliases, errors at the original call site, recovery, subclass effects and callbacks installed before termination. [Gathering checks](check_gather.php) compare 5,040 permutations to Laravel's original sorter and exercise live changes, inherited priorities, exclusions, unknown classes and autoload effects. Both probes matched stock PHP independently and in the combined build. Changing the checked EncryptCookies or Route source in a disposable copy caused the corresponding build to reject it.

Four guest requests to /private produced identical middleware traces on reusable and standalone builds, including 45 injected hits across seven classes and seven native resolutions of the seven-element list. The first dispatch used Laravel. The standalone build contained 4,818 compiled vendor modules. VM tracing confirmed Application, Router and EncryptCookies were loaded from the compiled set.

Use the [framework setup prerequisites](../../examples/frameworks/README.md) and run from the repository root.

```sh
set -eu
cargo build --release --locked
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
bench=benchmarks/laravel
cp "$bench/auth.php" "$bench/memory_owner.php" "$bench/memory_session.php" "$app/"
flags=actions,session,cookies,history,transients,routes,wire,guards,factories
for variant in base injected gather both; do
  opts=$flags
  case "$variant" in
    injected|gather) opts="$opts,$variant" ;;
    both) opts="$opts,injected,gather" ;;
  esac
  target/release/phpc build --composer --laravel-http="$opts" "$app/auth.php" "$out/$variant"
  case "$variant" in
    base|both) target/release/phpc standalone --composer-vm --laravel-http="$opts" "$app/auth.php" "$out/$variant-vm" ;;
  esac
done
mv "$app" "$out/stock"

export APP_KEY="$(php -n -r 'echo "base64:",base64_encode(random_bytes(32));')"
for name in injected gather; do
  probe="$bench/check_$name.php"
  PHPC_STATE_DIR="$out/$name-stock" php -n "$probe" "$out/stock" > "$out/$name.stock"
  PHPC_STATE_DIR="$out/$name-staged" PHPC_FACTORY_TRACE=1 PHPC_HTTP_TRACE=1 \
    php -n -d extension="$out/both/native.so" "$probe" "$out/both/app" > "$out/$name.out" 2> "$out/$name.trace"
  cmp "$out/$name.stock" "$out/$name.out"
done
test "$(grep -c '^phpc_injected ' "$out/injected.trace")" -eq 32
test "$(grep -cx 'phpc_http native 7' "$out/gather.trace")" -ge 5040
python3 "$bench/auth.py" "$out/stock/auth.php" "$out/both-vm"
for i in 1 2 3 4; do
  case "$i" in
    1) set -- base injected both gather ;;
    2) set -- injected gather base both ;;
    3) set -- gather both injected base ;;
    4) set -- both base gather injected ;;
  esac
  python3 "$bench/auth_profile.py" --middleware --cycles 100 \
    "$out/$1" "$out/$2" "$out/$3" "$out/$4" > "$out/p$i.json"
done
python3 "$bench/auth_load.py" --baseline-vm "$out/base-vm" "$out/both-vm" \
  --workers 8 --cycles 100 --rounds 8 > "$out/matched.json"
```

# CORS construction and worker stalls

**Result:** Resolving both HandleCors instances took 2.79 µs vs 11.19 µs per request. Whole-request savings were smaller: server time fell from 244.32 to 237.50 µs, and median run throughput rose from 15,096 to 15,587 requests/s. Under paced load the results did not show a consistent tail improvement.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0.\
**Status:** Current.

At high offered rates, a client waiting for the previous response could miss many subsequent deadlines. Looking only at completed request throughput obscures that delay.

## CORS semantics and isolation

Laravel resolves HandleCors once during dispatch and again during termination, even for requests outside configured CORS paths. Each default Fruitcake CorsService has a constructor with an optional options array. Its no-argument path starts with fresh state. Reusing the service would be unsafe for this fixture because `setOptions` retains values for omitted keys. The [cors option](https://nwidart.github.io/phpc/guides/composer-builds/#cors-service-resolution) checks both live registrations before constructing the pair. It leaves handling and policy decisions in PHP.

The [differential probe](check_cors.php) compares allowed and denied origins, OPTIONS and preflights, credentials, response headers, host-specific paths, changed configuration, skip callbacks and recovery. It also checks identity, singleton and factory changes, extenders, contextual and explicit options, and hooks installed between dispatch and termination. Stock and optimized outputs matched. Four guest requests to /private produced seven direct constructions on both reusable and standalone builds, after one regular resolution. VM tracing confirmed both classes loaded as compiled modules.

## Cost of construction

Six alternating pairs of [instrumented reusable builds](auth_profile.py) each ran 100 authenticated scenarios after warmup. These are medians of run medians in µs per request. CORS time includes the two middleware resolutions and sits inside the other measurements. All six pairs favored the new option in every row.

| Phase | Previous | CORS |
|---|---:|---:|
| Both HandleCors resolutions | 11.19 | 2.79 |
| All dispatch resolutions | 16.19 | 12.29 |
| All termination resolutions | 15.13 | 11.06 |
| Whole termination | 30.67 | 26.73 |
| Server total | 244.32 | 237.50 |

On macOS arm64 with 16 logical CPUs, PHP 8.4.29 NTS and Laravel 13.46.0, eight [unpaced clients](auth_load.py) completed 230,400 timed requests without errors across eight alternating pairs. Each client had one outstanding request. Throughput divides total requests by summed run time. The new build won seven pairs. One slow baseline run at 11,589 requests/s influenced the aggregate. Median run throughput rose from 15,096 to 15,587 requests/s. One-minute load moved from 23.25 to 22.67.

| Standalone | Aggregate requests/s | p50 | p95 | p99 | Maximum | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|
| Previous | 14,611 | 508 µs | 678 µs | 888 µs | 9.43 ms | 191 |
| CORS | 15,595 | 495 µs | 643 µs | 859 µs | 10.06 ms | 81 |

## Paced clients

The [paced driver](auth_paced.py) assigns each worker a separate connected loopback client. Clients share a monotonic start time and stagger their deadlines across the offered rate. Each lane holds one outstanding request and sends late requests in order without dropping slots or shifting future deadlines. The tests preserve the 18-request authenticated scenario, including CSRF failures, encrypted cookies, alternating identities, logout and recovery. The workload uses in-memory users and array sessions, with no password checks, remote I/O or database. It exercises construction on every request. CORS response policies are tested separately.

* **Scheduled latency** runs from the intended start through response validation.
* **Client time** starts just before request preparation and includes local transport and validation. Late starts add to scheduled latency. Backlog measures how far the previous completion extended past this request's deadline. The remaining start delay includes timer wakeup and scheduling.
* **Worker wall time** begins after reading the first request line and ends after the final response write. The worker reports parsing plus handling, termination, and reset plus output. CPU time is the change in user and system process time from `getrusage` across that interval. Descheduling, socket waits and clock granularity can all affect wall time relative to CPU time.
* Timed workers buffer fixed-size records and write them to private state at EOF after all lanes finish. The driver requires one record per request, discards the warmup scenario, and reports percentiles, stall counts and the eight slowest worker and scheduled samples per run. Timed runs include instrumentation overhead. Startup is excluded. No credentials or response bodies are stored in the measurements.

A preliminary test exposed roughly 5 ms of first-slot lateness after a long synchronization sleep on this Mac. The reported comparisons limit individual sleeps to 1 ms and include remaining delays. CPU load was shared with other processes. The schedule controls offered demand, with no CPU pinning or guarantee of immediate admission.

### Eight workers

Each rate and build had six runs of 7,200 requests, totaling 259,200 validated requests. Rate and build order alternated. Load moved from 20.92 to 20.11. All percentiles are medians of run percentiles. Counts and maxima span every run. Rates are aggregate, times in ms.

| Offered/s | Build | Median achieved/s | Scheduled p99 | Client p99 | Worker p99 | Worker max | Worker over 2 ms |
|---:|---|---:|---:|---:|---:|---:|---:|
| 4,000 | Previous | 3,999 | 2.88 | 1.06 | 0.67 | 7.24 | 16 |
| 4,000 | CORS | 3,999 | 2.17 | 1.03 | 0.65 | 8.72 | 18 |
| 10,000 | Previous | 9,993 | 4.46 | 0.96 | 0.61 | 7.47 | 12 |
| 10,000 | CORS | 9,992 | 10.97 | 1.07 | 0.69 | 8.27 | 33 |
| 14,000 | Previous | 13,965 | 20.89 | 1.15 | 0.70 | 3.91 | 10 |
| 14,000 | CORS | 13,915 | 11.63 | 1.15 | 0.71 | 3.86 | 8 |

At 14,000/s with CORS, 16,607 responses took over 2 ms from their deadlines. Of those, 16,574 completed within 2 ms once the client started. The previous request on the same connection was still outstanding more than 2 ms after the deadline in 15,459 cases. Across the three rates, 58 of 59 worker stalls on the new build consumed less than 1 ms of worker CPU. This does not isolate a particular OS or transport cause. The 10,000/s comparison went the other way and varied widely between rounds. These results do not establish a consistent tail improvement from CORS alone.

### Changing the number of workers

A separate experiment used the **same CORS executable** in both positions, with 400 scenarios in each sample. Eight workers ran 50 cycles each and ten ran 40 each. That changes both the number of client processes and the rate per connection. All 172,800 requests passed. One-minute load moved from 19.38 to 28.37.

| Offered/s | Workers | Median achieved/s | Scheduled p99 | Client p99 | Worker p99 | Scheduled over 2 ms |
|---:|---:|---:|---:|---:|---:|---:|
| 10,000 | 8 | 9,993 | 15.38 ms | 1.29 ms | 0.82 ms | 8,935 |
| 10,000 | 10 | 9,993 | 5.32 ms | 1.07 ms | 0.61 ms | 3,336 |
| 14,000 | 8 | 12,960 | 45.33 ms | 1.28 ms | 0.79 ms | 24,610 |
| 14,000 | 10 | 13,848 | 18.79 ms | 1.52 ms | 0.89 ms | 16,328 |

Ten workers reduced scheduled p99 in five of six pairs at each rate. At 14,000/s the additional capacity helped absorb backlog while client and worker p99 rose. The eight-worker results also varied substantially between experiments. Compare within each paired experiment. The tests do not establish an optimal pool size. A separate load generator and a bounded admission queue would help distinguish local scheduling delays from service saturation.

## Reproduce

Use the [framework setup prerequisites](../../examples/frameworks/README.md) and a fresh copy of the current auth fixture for **both** builds. Older standalone builds lack the timed mode. The auth and pacing drivers launch the private workers themselves.

```sh
set -eu
cargo build --release --locked
bench=benchmarks/laravel
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
cp "$bench/auth.php" "$bench/memory_owner.php" "$bench/memory_session.php" "$app/"
flags=actions,session,cookies,history,transients,routes,wire,guards,factories,injected,gather
for variant in base fast; do
  opts=$flags
  if [ "$variant" = fast ]; then opts="$opts,cors"; fi
  target/release/phpc build --composer --laravel-http="$opts" "$app/auth.php" "$out/$variant"
  target/release/phpc standalone --composer-vm --laravel-http="$opts" "$app/auth.php" "$out/$variant-vm"
done
mv "$app" "$out/stock"

export APP_KEY="$(php -n -r 'echo "base64:",base64_encode(random_bytes(32));')"
PHPC_STATE_DIR="$out/state-stock" php -n "$bench/check_cors.php" "$out/stock" > "$out/stock.txt"
PHPC_STATE_DIR="$out/state-fast" PHPC_FACTORY_TRACE=1 php -n -d extension="$out/fast/native.so" \
  "$bench/check_cors.php" "$out/fast/app" > "$out/fast.txt" 2> "$out/trace"
cmp "$out/stock.txt" "$out/fast.txt"
test "$(grep -c '^phpc_cors ' "$out/trace")" -eq 59
python3 -B "$bench/test_auth_paced.py"
python3 "$bench/auth.py" "$out/stock/auth.php" "$out/fast-vm"
for i in 1 2 3 4 5 6; do
  if [ $((i % 2)) -eq 1 ]; then set -- base fast; else set -- fast base; fi
  python3 "$bench/auth_profile.py" --middleware --cycles 100 "$out/$1" "$out/$2" > "$out/p$i.json"
done
python3 "$bench/auth_load.py" --baseline-vm "$out/base-vm" "$out/fast-vm" \
  --workers 8 --cycles 100 --rounds 8 > "$out/matched.json"
python3 "$bench/auth_paced.py" "$out/base-vm" "$out/fast-vm" \
  --workers 8 --cycles 50 --rates 4000 10000 14000 --rounds 6 > "$out/paced.json"
python3 "$bench/auth_paced.py" "$out/fast-vm" "$out/fast-vm" \
  --workers 8 --candidate-workers 10 --cycles 50 --rates 10000 14000 --rounds 6 > "$out/size.json"
```

# Session contention and authenticated Laravel execution

**Result:** The new lock layout helped sessions that used to share a lock: four IDs on one stripe went from 3,862 to 15,118 updates/s. Same-ID throughput fell 5.2%, in exchange for shorter read tails. The full authenticated workload showed no consistent throughput gain.\
**Setup:** Shared macOS arm64 host, 16 logical CPUs, PHP 8.4.29, Laravel 13.46.0. Previous revision `b4b00d3`.\
**Status:** Current.

The [memory backend](memory.md) now supports **16 KiB per serialized session** in the same 3,936,256-byte segment. It separates 512 request locks from 64 short storage locks. Workers open 577 store descriptors each at startup. The former handler held a storage stripe for the entire Laravel action and limited each session to 721 bytes.

Giving waiting workers a chance to acquire a hot lock improved tail latency at some cost to its median and throughput.

## Lock behavior

The [four-process handler probe](lock_contention.php) checks 200 increments per process per case with a 200 µs sleep between read and write. It verifies the final count of each ID. The deliberately colliding IDs have distinct initial slots within one stripe and distinct request locks in the new design. The other cases use a single shared ID or four different stripes. Read time includes lock acquisition, lookup and copying. Only this test simulates application work.

Medians of eight runs per build, with the largest single read across all eight runs in the last column. Times are in microseconds.

| IDs | Build | Updates/s | Read p50 | Read p95 | Read p99 | Worst read |
|---|---|---:|---:|---:|---:|---:|
| Four on one stripe | Previous | 3,862 | 1.98 | 4,300 | 12,900 | 55,381 |
| Four on one stripe | Current | 15,118 | 2.79 | 23 | 44 | 175 |
| Same ID | Previous | 3,867 | 1.98 | 3,899 | 11,763 | 33,280 |
| Same ID | Current | 3,667 | 539 | 2,443 | 3,752 | 14,035 |
| Separate stripes | Previous | 15,486 | 1.96 | 4.04 | 8.38 | 28 |
| Separate stripes | Current | 15,259 | 2.54 | 4.23 | 7.46 | 32 |

The previous same-ID median includes a worker immediately reacquiring the lock while peers waited. The new best-effort handoff reduces repeated reacquisition. Same-ID throughput fell 5.2%. Separate-stripe throughput fell 1.5%. All 38,400 updates in this sweep were accounted for.

## End-to-end load

The [paired driver](contention.py) alternated the previous revision (`b4b00d3`) and current standalone VM builds, with identical per-round arrival sequences. Each received 57,600 offers per sweep, in eight runs of 7,200 arrivals at 28,000/s in bursts of 16. Eight workers had three queue slots each. The 64 clients had one outstanding request each, so this workload rarely exercises same-ID contention. The dispatch cutoff was 1 ms. Timely means a validated reply within 2 ms of its scheduled arrival, including expected errors. No extra padding was used. Startup and warmup were excluded.

Both variants used PHP 8.4.29, Laravel 13.46.0 and the same compiler options on a shared macOS arm64 host with 16 logical CPUs. These short runs include local transport and exclude public networking, TLS and database queries. Rates and scheduled p99 are medians of run values. Worst is the maximum across validated responses. Counts are totals.

| Test order | Build | Timely/s | Validated | Within 2 ms | Unserved | p99 ms | Worst ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Laravel first | Previous | 17,235 | 34,520 | 34,448 | 23,080 | 1.53 | 3.98 |
| Laravel first | Current | 17,115 | 34,646 | 34,578 | 22,954 | 1.52 | 3.40 |
| Interleaved | Previous | 17,961 | 36,021 | 35,972 | 21,579 | 1.50 | 3.38 |
| Interleaved | Current | 15,270 | 32,489 | 32,192 | 25,111 | 1.86 | 7.98 |

The first experiment interleaved the synthetic controls immediately before each Laravel sample. Current timely throughput fell 15% and won only two of eight pairs. One-minute load ranged from 48.5 to 54.7. Repeating with all Laravel samples before any handler tests (`--separate`) gave four wins per build at load 41.4–50.2. The table above uses that separate sweep for the handler results. The cause of the variation is unresolved. Both sweeps validated every dispatched response and dropped no producer records. Busy clients, queue limits and deadlines left about 40% of offers unserved in the separate sweep.

## Framework costs

The [profiler](auth_profile.py) ran three independent passes in temporary copies of the reusable build. Each pass discarded 18 warmup requests and validated 1,800 more across login, protected actions, guest access, failed actions, CSRF rejection and logout. One worker shared the store with its owner. Timings include instrumentation. Time starts after receiving the request line and ends after writing the response, before logging. Medians of different phases need not add to the total.

| Phase | p50 µs | p95 µs |
|---|---:|---:|
| Request parsing | 6.04 | 10.29 |
| Private session directory checks | 22.21 | 29.25 |
| Kernel handling | 198.81 | 247.58 |
| Handler finish | 0.29 | 0.38 |
| Termination | 25.96 | 30.50 |
| Worker reset | 1.42 | 1.79 |
| Response serialization | 4.21 | 5.21 |
| Socket write | 5.88 | 8.04 |
| **Total** | **265.90** | **329.04** |

The maximum total was 632 µs in the phase pass. The directory check belongs to this fixture and protects against loss or substitution of the session root.

The framework pass subtracts nested timed calls before summing self time per request. Middleware bodies and pipeline overhead outside nested probes took a median 49.25 µs, cookie encryption and decryption 27.48 µs, StartSession methods 24.15 µs and handler read, serialization, write and destroy 13.71 µs. CORS path matching cost 13.79 µs on these nonmatching routes. Response preparation ran 3,300 times over 1,800 requests, taking 13.79 µs per request at the median. Route middleware can mutate a response between preparations. Any optimization needs to preserve those changes, event order and overrides.

The separate container pass counted 83,600 calls to Application::make during handling and 31,500 during termination. Their median aggregated self times were 29.96 and 14.63 µs respectively. These overlap work in the other passes. The profile points to more work in framework dispatch than in the uncontended session handler.

## Reproduction

Follow [the setup and build steps](memory.md#reproduce) to create the current standalone and moved stock fixture. Keep each revision in its own directory with a `worker` executable and matching `stock/` sources. For the previous version use the same project dependencies and flags with the three fixture files from `b4b00d3`. Run only one owner at a time on hosts with small SysV quotas.

```sh
php -n "$bench/test_memory_session.php"
for bytes in 0 8192 15360; do
  python3 -B "$bench/concurrent_auth.py" "$out/stock/auth.php" "$out/worker" --payload-bytes "$bytes"
done
php -n "$bench/lock_contention.php" "$out/stock"
python3 -B "$bench/contention.py" "$previous" "$out" --rounds 8 --separate > "$out/separate.json"
python3 -B "$bench/contention.py" "$previous" "$out" --rounds 8 > "$out/interleaved.json"
target/release/phpc build --composer --laravel-http="$flags" "$out/stock/auth.php" "$out/reusable"
python3 -B "$bench/auth_profile.py" --memory --cycles 100 "$out/reusable" > "$out/phases.json"
python3 -B "$bench/auth_profile.py" --memory --framework --cycles 100 "$out/reusable" > "$out/framework.json"
python3 -B "$bench/auth_profile.py" --memory --container --cycles 100 "$out/reusable" > "$out/container.json"
```

All nine concurrent scenarios passed on stock, moved standalone and mixed workers. The optional padding leaves room for Laravel's own serialized attributes. The action checks its contents on return visits and the client checks confirmation on successful and deliberately failed concurrent actions. Direct binary handler tests cover the full 16 KiB, failed growth, wraparound, malformed continuations, partial updates, expiry, shrink, deletion and incompatible owner descriptors. Larger records reduce capacity within each stripe. This remains a volatile single-host experiment.

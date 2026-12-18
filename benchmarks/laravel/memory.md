# Shared memory, session locking and adaptive dispatch

**Result:** Shared-memory sessions beat file sessions in every matched pair: at 14,000 offered/s with a 1.5 ms cutoff, 99.45% of offers were timely vs 74.57% with shared files. With adaptive dispatch at 28k, median timely throughput rose 56% and median worker CPU fell 35.5%. The memory mode stayed below the pinned array control, and the 28k memory runs left roughly a third of offers unserved.\
**Setup:** Shared macOS arm64 host, 16 logical CPUs, PHP 8.4.29, Laravel 13.46.0. Initial handler at `b4b00d3`.\
**Status:** Historical: superseded by [Session contention and authenticated Laravel execution](contention.md).

## Scope

The [authenticated Laravel fixture](auth.php) has an opt-in, single-host memory backend. The old array and file modes are unchanged. The [pool estimator](../../src/pool/adaptive.rs) is independent of Laravel. The private [receiver](../../examples/admission/main.rs) can use it with any storage policy. Neither option is enabled by default.

## Session lifetime

The [owner](memory_owner.py) starts the same executable in `--memory-owner` mode with a new private session directory and the group's application key. It stays alive across worker replacements. The [PHP owner](memory_owner.php) creates one exclusive 0600 System V segment of 3,936,256 bytes, a random nonce, an authenticated descriptor and private advisory lock files. A worker checks the owner lock, descriptor, segment size and nonce before attaching. Session records live in shared memory. The files provide discovery and locking. All workers must trust the directory, run as the same user and use compatible configuration and keys.

The [session handler](memory_session.php) hashes the decoded 40-byte Laravel ID with CRC32. Different ciphertexts for the same session acquire the same exclusive request lock. Each worker opens its own descriptors at startup. The versioned descriptor signature prevents old and new lock layouts sharing a store.

- One of 512 request locks covers read through save or invalidation, including the action. Unrelated sessions can still share this lock. A waiting worker sets a hint in shared memory. If the previous holder tries to reacquire the same contended lock within 75 µs, it yields for 75 µs. The hint is best effort. Only the file lock controls access and there is no FIFO guarantee.
- One of 64 storage locks protects an individual read, write or delete. A worker takes it after the request lock and releases it before returning to Laravel. A first read does not reserve a slot, so a save probes again. Each acquisition has a two-second timeout. Request locks retry after 50 µs. Storage locks retry four times immediately, then sleep for 10 µs between attempts. After dispatch a lost response is ambiguous and the pool never automatically retries it.
- Login and logout delete the old ID before releasing its request lock. The replacement is saved under its own lock. Workers never hold two request locks. Rotation is not a crash-atomic transaction.
- Each stripe has 80 pages of 768 bytes. A record occupies 1 to 23 pages, each with a 47-byte header and up to 721 data bytes. The cap is 16,384 serialized bytes, including Laravel metadata. Linear probing checks full IDs, page order, expiry and total length. Pages need not be adjacent. Deleted and expired space is reusable. A stripe can hold 80 small records or three maximum-size records. Free space in other stripes is unavailable.
- The handler checks capacity before writing and scrubs released pages on shrink or deletion. A dirty marker covers all page changes. Interrupted updates block the whole affected stripe until the store is recreated. Missing saves, oversize records and exhaustion fail the fixture. There is no eviction or background collection.
- Owner shutdown follows worker exit. EOF triggers segment removal and cleanup of owned files. A forced owner kill can leave an orphaned segment. A stale descriptor cannot establish ownership, and existing workers check the owner lock on each acquisition. This volatile test backend has no restart recovery, replication, general Laravel session size support or cross-host locking.

## Concurrency checks

The [four-worker probe](concurrent_auth.py) bypasses the load driver's per-client serialization. It races authenticated increments using identical cookies and then distinct encrypted cookies for the same ID. It verifies contiguous visit counts, four failed actions that still persist their increments, a worker replacement and isolation of a second user. Four simultaneous logout attempts must yield one success and three CSRF rejections. Stale cookies must lose access. Stock PHP, relocated standalone and mixed groups passed. The [handler tests](test_memory_session.php) also cover a full stripe, oversized writes, lock exclusion, independent stripes, expiration, interrupted records, wrong keys and owner loss.

## Adaptive dispatch

Create an `AdaptiveDeadline` for one workload and pass the original scheduled instant plus `budget()` to the [deadline APIs](deadlines.md). Call `observe` on each validated response. Expirations have no service sample. The estimator starts at half the target, then updates after 32 completions and every 16 thereafter. It reserves 110% of the nearest-rank p95 from the last 128 completed service times, clamped to 20–75% of the target. Service time includes socket transport and lock contention and excludes waiting in the pool queue. A 2 ms target therefore gives a dispatch budget between 0.5 and 1.6 ms. These are experimental parameters. The cutoff controls when work may start. It never interrupts PHP after dispatch.

## Original matched load

These historical results used the initial 64 request locks and one 721-byte slot per ID at commit `b4b00d3`. See [the follow-up study](contention.md) for measurements of the current handler.

The [generator](admission.py) uses the [same independent schedule and accounting](admission.md) as the prior deadline study. Each configuration received six rounds of 7,200 arrivals in bursts of 16 for 64 clients. Eight workers each had one active request and three waiting slots. The driver reverses configuration order between rounds. Worker startup, owner setup and 18 warmup requests per worker are excluded. Each sample has a new store. The producer and workers shared a 16-logical-CPU macOS arm64 host with PHP 8.4.29 and Laravel 13.46.0.

`least` uses worker-local arrays and pinned clients. `shared` moves clients between workers using the file driver. `memory` uses the same placement with the new locked store. Both shared modes use external private directories with the file cleanup lottery disabled. The array control differs in placement and cleanup. The load driver allows one outstanding request per logical client. The separate concurrency probe tests simultaneous access to a single session. No public network, TLS or database is included.

Timely means the full validated response arrived within 2 ms of its scheduled slot, including intentional 409s. Percentages count all offers. Rates, adaptive cutoffs, CPU times and p99 are medians of the six per-run measures. Worst is the maximum scheduled latency across validated responses. Rejected includes expirations and all slots without a response. Each row represents 43,200 offers.

### 14,000 offered/s

| Storage | Cutoff (ms) | Valid/s | Timely/s | Timely share | Rejected | CPU p50 (µs) | Scheduled p99 (ms) | Worst (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Shared files | 1.0 | 9,604 | 9,573 | 67.14% | 14,017 | 558 | 1.75 | 10.87 |
| Shared files | 1.5 | 11,227 | 10,406 | 74.57% | 8,538 | 558 | 2.26 | 15.74 |
| Shared files | adaptive (1.03) | 9,181 | 9,082 | 64.87% | 14,898 | 566 | 2.51 | 11.87 |
| Shared RAM | 1.0 | 13,402 | 13,401 | 95.77% | 1,827 | 345 | 1.52 | 2.39 |
| Shared RAM | 1.5 | 13,917 | 13,911 | 99.45% | 221 | 349 | 1.70 | 2.23 |
| Shared RAM | adaptive (1.34) | 13,873 | 13,872 | 98.02% | 836 | 344 | 1.64 | 6.09 |

### 28,000 offered/s

| Storage | Cutoff (ms) | Valid/s | Timely/s | Timely share | Rejected | CPU p50 (µs) | Scheduled p99 (ms) | Worst (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Local array | 1.0 | 20,482 | 20,482 | 71.59% | 12,224 | 316 | 1.38 | 8.05 |
| Local array | 1.5 | 20,631 | 20,627 | 74.47% | 11,025 | 318 | 1.79 | 2.14 |
| Local array | adaptive (1.51) | 20,771 | 20,765 | 73.20% | 11,561 | 318 | 1.76 | 2.28 |
| Shared files | 1.0 | 11,923 | 11,889 | 42.56% | 24,764 | 566 | 1.81 | 5.99 |
| Shared files | 1.5 | 12,057 | 9,543 | 33.30% | 24,765 | 566 | 2.29 | 6.11 |
| Shared files | adaptive (1.07) | 11,950 | 11,908 | 42.79% | 24,655 | 564 | 1.90 | 3.21 |
| Shared RAM | 1.0 | 18,586 | 18,586 | 66.64% | 14,412 | 362 | 1.48 | 1.81 |
| Shared RAM | 1.5 | 18,574 | 18,512 | 65.79% | 14,586 | 362 | 1.94 | 4.26 |
| Shared RAM | adaptive (1.43) | 18,630 | 18,609 | 65.76% | 14,737 | 364 | 1.88 | 7.17 |

### What changed

Shared RAM beat file sessions on timely responses/s in every matched pair at both rates and all three cutoffs. With adaptive dispatch at 28k, median timely throughput rose by 56% and median worker CPU fell by 35.5%. The memory mode remained below the pinned array control. The storage modes have different lock and persistence behavior, so the timings cannot isolate filesystem cost alone.

The adaptive cutoff tracked service cost, but a fixed cutoff still won some comparisons. At 14k the 1.5 ms memory cutoff led adaptive in all six pairs by a median of 47 timely responses/s. At 28k adaptive won only two of six pairs against 1 ms, and the 1 ms policy had lower scheduled p99. Adaptive settings remain opt-in. The 28k memory runs left roughly a third of all offers unserved. A high success rate among completed responses alone would conceal that overload.

Across 648,000 offers, 454,934 responses validated and 447,524 completed within 2 ms. The 193,066 unserved slots comprised 96,614 queued expirations, 53,606 full queues, 41,891 busy clients, 461 rejections at deadline admission and 494 stale slots. No producer records dropped. The memory backend verified 212,581 responses, including 154,249 transfers within a live session. Neither sweep left a System V segment behind. One-minute host load ranged from 5.3 to 20.5 in the 28k sweep and 18.4 to 20.8 at 14k. Compare policies within each sweep. These short runs do not establish sustainable capacity.

## Reproduce

Use the [framework setup instructions](../../examples/frameworks/README.md) with a 64-bit Unix PHP build that includes shmop and POSIX support under `php -n`. The installed framework dependencies in this run required PHP 8.4.1 or later. Allow 577 store descriptors per worker and owner plus normal PHP files and sockets. The two-handler test needs twice that headroom. Run one memory store at a time on hosts with a small System V allocation limit. The isolated handler tests also passed under PHP 8.3.38.

```sh
set -eu
bench=benchmarks/laravel
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
cp "$bench/auth.php" "$bench/memory_owner.php" "$bench/memory_session.php" "$app/"
cargo build --release --locked --bin phpc --example admission
flags=actions,session,cookies,history,transients,routes,wire,guards,factories,injected,gather,cors
target/release/phpc standalone --composer-vm --laravel-http="$flags" "$app/auth.php" "$out/worker"
mv "$app" "$out/stock"

cargo test --locked --lib --test admission --test pool --example admission
php -n "$bench/test_memory_session.php"
python3 -B "$bench/test_admission.py"
python3 -B "$bench/concurrent_auth.py" "$out/stock/auth.php" "$out/worker"
python3 -B "$bench/admission.py" "$out/worker" --queues 3 --bursts 16 --rate 28000 \
  --policies least shared memory --dispatch-us 1000 1500 adaptive > "$out/28000.json"
python3 -B "$bench/admission.py" "$out/worker" --queues 3 --bursts 16 --rate 14000 \
  --policies shared memory --dispatch-us 1000 1500 adaptive > "$out/14000.json"
```

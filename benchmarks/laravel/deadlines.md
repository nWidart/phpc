# Dispatch deadlines and shared Laravel sessions

**Result:** A 1.5 ms dispatch deadline helped file sessions most: at 14,000 offered/s, pinned file sessions went from 52.7% to 71.6% timely. Moving sessions between workers did not improve latency on its own. At 28,000/s a 1 ms budget kept 11,837 timely responses/s, but 24,707 of 43,200 slots got no response.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29, Laravel 13.46.0. Eight workers, 64 clients.\
**Status:** Current.

For the subsequent [shared-memory and adaptive deadline experiments](memory.md), use the same generator with the updated fixture.

## Runtime contract

[Pool](../../src/pool/mod.rs) accepts an optional absolute Rust `Instant` through `try_submit_until(index, frame, deadline)` or `try_schedule_until(&mut session, frame, deadline)`. The original APIs keep their existing behavior.

- A deadline limits when dispatch can start. The pool checks admission, wakes the writer for the earliest queued deadline even behind an older job, and checks again immediately before writing. Remaining jobs retain FIFO order. Expiration can release queue space while PHP is still processing an earlier request.
- `TimedOut` returned by submission or by consuming a ticket certifies that the pool never started its socket write. A queued expiry still needs to be consumed before reusing a handle. Dropping the ticket invalidates that handle. The pool never replays requests.
- After the write begins, the existing worker I/O timeout applies. The reader drains the response even after the dispatch deadline. A lost response yields `BrokenPipe` and invalidates the session. A busy client or full eligible queue yields `WouldBlock`. OS scheduling and blocking writes can delay dispatch or notification. This API cannot guarantee a completion deadline.
- [Session::default()](../../src/pool/session.rs) keeps the first worker generation. Opt in with `Session::shared()` only when every worker uses the same keys, compatible configuration and shared state. The pool then considers current load on every submission. The last admitted index may change, including after clean replacement. A handle never moves across pools. Only one outstanding operation is allowed per handle.

The caller must associate one handle with one logical session across cookie rotations and apply validated responses in order. Separate handles presenting the same cookie have no mutual exclusion. This prototype does not implement a public cookie router, distributed locking or crash recovery. [Gated tests](../../tests/admission.rs) cover losing tickets, clean replacement, expiry without wire traffic, credit recovery and draining after dispatch.

## External storage and isolation

The [authenticated fixture](auth.php) defaults to process-local array sessions. Setting `PHPC_SESSION_DIR` opts into Laravel's file driver on a local filesystem. Use an existing private absolute directory owned by the worker user, mode 0700, separate from both the app and each worker's `PHPC_STATE_DIR`. The fixture uses PHP's POSIX extension, checks directory permissions and identity before handling each request, and stops if the directory disappears or is replaced. These checks assume trusted paths. Storage errors occurring during an operation can still lose updates.

[The handoff probe](shared_auth.py) alternates requests between two workers, replaces the worker that handled both logins and verifies both identities through the replacement. It checks stale sessions, protected routes, crossed CSRF tokens, failed requests, logout, visit counts and a separate store with the same key. Stock PHP, relocated standalone and mixed pairs passed. Application secrets, worker state, cookies and file storage stay outside the package.

The disposable file fixture sets the session lottery to zero and logging to null. The harness removes its private directory after the run. A persistent deployment needs its own cleanup policy. The [isolated collection probe](file_gc.php) measured median Laravel file collection times of 0.019, 1.21, 4.99 and 7.34 ms with 0, 250, 1,000 and 2,000 live files respectively. Each case used 30 warm sweeps without expired files after verifying removal of an expired control. The original skeleton can perform that scan synchronously on 2% of requests. This cost is excluded from the file results below.

## Matched load

The [independent producer](admission.md) sent bursts of 16 to 64 clients and eight workers with one active and three waiting slots each. Six rounds of 7,200 arrivals per configuration reversed order every other round. Each row represents 43,200 slots. PHP 8.4.29, Laravel 13.46.0, macOS arm64, 16 logical CPUs. One-minute load ranged from 8.6 to 17.6 at 14k offers/s and 16.1 to 22.5 at 28k. Rates were tested in separate sweeps on the same host as the producer.

`least` uses pinned array sessions. `file` pins sessions with shared file storage. `shared` uses the same file store and allows movement. Comparing the two file configurations isolates placement. The array control also differs in cleanup, logging and directory checks. Dispatch budgets start at the original scheduled slot. Off retains the receiver's 2 ms stale check. In all cases timely means a verified response within 2 ms, including expected 409s. Percentages include all offers. Rates and p99 are medians of the six run values. Worst is the slowest validated response. Expired counts only queued expirations. Rejected includes every slot without a verified response, including expirations. Worker timing counts independently match dispatched requests.

### 14,000 offered/s

| Policy | Cutoff µs | Valid/s | Timely/s | Timely share | Rejected | Expired | Queue p99 ms | Scheduled p99 ms | Worst ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| least | off | 13,703 | 13,693 | 97.0% | 1,010 | 0 | 1.21 | 1.78 | 4.99 |
| least | 1500 | 13,659 | 13,657 | 97.4% | 1,091 | 173 | 1.18 | 1.75 | 2.54 |
| file | off | 11,645 | 7,385 | 52.7% | 7,435 | 0 | 2.53 | 3.63 | 20.68 |
| file | 1500 | 10,795 | 9,983 | 71.6% | 9,760 | 5,260 | 1.29 | 2.24 | 10.19 |
| shared | off | 12,091 | 5,235 | 33.9% | 7,094 | 0 | 2.37 | 3.48 | 11.12 |
| shared | 1500 | 11,692 | 10,602 | 73.5% | 7,889 | 5,905 | 1.28 | 2.25 | 7.56 |

### 28,000 offered/s

| Policy | Cutoff µs | Valid/s | Timely/s | Timely share | Rejected | Expired | Queue p99 ms | Scheduled p99 ms | Worst ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| least | off | 20,728 | 20,714 | 71.3% | 11,559 | 0 | 1.24 | 1.76 | 5.03 |
| least | 1500 | 21,131 | 21,131 | 75.3% | 10,686 | 21 | 1.19 | 1.70 | 2.06 |
| file | off | 11,962 | 2,459 | 8.6% | 24,745 | 0 | 2.52 | 3.58 | 8.23 |
| file | 1500 | 12,155 | 10,016 | 35.3% | 24,592 | 5,721 | 1.43 | 2.28 | 6.74 |
| shared | off | 12,054 | 1,349 | 4.5% | 24,790 | 0 | 3.33 | 5.12 | 14.59 |
| shared | 1500 | 12,040 | 9,464 | 32.1% | 25,326 | 7,729 | 1.43 | 2.30 | 18.85 |

### Additional dispatch budgets at 28,000 offered/s

| Policy | Cutoff µs | Valid/s | Timely/s | Timely share | Rejected | Expired | Queue p99 ms | Scheduled p99 ms | Worst ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| shared | 1000 | 11,870 | 11,837 | 42.6% | 24,707 | 16,853 | 0.93 | 1.82 | 8.11 |
| shared | 1250 | 11,895 | 11,564 | 40.6% | 25,094 | 10,226 | 1.18 | 2.11 | 9.11 |
| shared | 1500 | 12,136 | 9,576 | 34.4% | 24,439 | 6,858 | 1.43 | 2.30 | 9.88 |

## Interpretation

- **Expiry helped file sessions most.** At both rates all six pairs favored a 1.5 ms cutoff over no dispatch deadline for timely throughput on each file policy. With array sessions the same cutoff rarely triggered. At 14k the median paired change was −19 timely responses/s.
- **Movement alone did not improve latency.** With no deadline, the moving policy lost to pinned file sessions on timely throughput in all six pairs at both rates. With 1.5 ms it won four of six at 14k and none at 28k. Rebalancing can keep more workers busy while filling their queues. Median worker CPU time ranged from 556 to 568 µs for the file policies and from 302 to 314 µs for the array control.
- **The budget sweep was separate**, with one-minute load from 19.8 to 23.0. At 28k, 1 ms beat 1.5 ms on timely throughput in all six pairs. Of 18,493 responses at 1 ms, only 69 missed the 2 ms target, but 24,707 of 43,200 slots received no response. This is overload shedding. The results do not establish a general default or capacity for production traffic.

Across all three sweeps the driver accounted for 648,000 offers. It verified 417,783 responses including 117,776 worker changes within a live session. It counted 58,746 queued expirations, 200 rejections at deadline admission, 103,020 capacity rejections, 68,043 busy clients, 208 stale arrivals and zero producer drops. There were no unexpected response, worker timing or framing failures. The same offered client schedule can reach different request steps after rejections.

## Reproduce

Use the [CORS build instructions](cors.md#reproduce) with the current auth fixture. Move the original project aside before launching. The generator creates and removes private storage, state and keys. These are local loopback measurements with in-memory users.

```sh
cargo build --locked --release --example admission
cargo test --locked --test admission --test pool --example admission
bench=benchmarks/laravel
python3 -B "$bench/test_admission.py"
python3 -B "$bench/shared_auth.py" "$out/stock/auth.php" "$out/fast-vm"
php -n "$bench/file_gc.php" "$out/stock"
for rate in 14000 28000; do
  python3 -B "$bench/admission.py" "$out/fast-vm" --rate "$rate" \
    --queues 3 --bursts 16 --policies least file shared --dispatch-us 0 1500 > "$out/$rate.json"
done
python3 -B "$bench/admission.py" "$out/fast-vm" --rate 28000 \
  --queues 3 --bursts 16 --policies shared --dispatch-us 1000 1250 1500 > "$out/budgets.json"
```

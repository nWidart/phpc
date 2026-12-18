# Session-aware admission under independent load

**Result:** Queue depth had the largest effect. At 14,000 arrivals/s in bursts of 16, three waiting slots per worker raised the least-loaded timely share from 46.7% to 94.8%. At 28,000 arrivals/s the median hid two slow rounds: goodput ranged from 10,353 to 21,155/s with three slots.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29, Laravel 13.46.0, CORS-enabled standalone VM build. Eight workers, 64 clients.\
**Status:** Current.

[Pool::try_schedule](../../src/pool/session.rs) takes a mutable session handle and a single request frame. Keep the handle alongside trusted application state, including across cookie rotations. Use a new handle only when starting an independent session. The pool keeps no global table of client IDs or cookies.

- By default the first accepted frame pins the handle to a specific process generation. Placement considers active and waiting requests across available workers, rotating ties. The snapshot can change during a scan. The pool checks capacity again under the worker's queue lock.
- Another request for the session must wait until the caller consumes its previous response with `Pending::wait` or `try_wait`. Apply its cookies and validate it before continuing. `WouldBlock` means nothing was admitted. A full pinned owner cannot spill returning traffic to a peer.
- Losing a response, abandoning a ticket, replacing a pinned process or presenting the handle to a different pool fails closed with `BrokenPipe`. An accepted request may already have changed server state. Never replay it automatically. Recycling still requires an application boundary that permits loss of local sessions.
- `try_submit(index, frame)` remains available for explicitly routed traffic. Both APIs share the same per-worker bound, including work already on the socket.

See [dispatch deadlines and shared file sessions](deadlines.md) for optional expiry and movement between workers. The original measurements below used pinned array sessions without dispatch expiry.

## Measured results

Eight workers, 64 clients, PHP 8.4.29, Laravel 13.46.0 and the CORS-enabled standalone VM build on macOS arm64 with 16 logical CPUs. Six paired rounds of 7,200 arrivals per configuration. Each table row covers 43,200 slots. Rates and p99 are medians of the six run values. Timely share and rejection counts include all rounds. Worst is the slowest validated response. Times are in milliseconds.

**Queue depth had the largest effect.** At 14,000 arrivals/s in bursts of 16, raising the least-loaded policy from zero to three waiting slots raised the timely share from 46.7% to 94.8%. Steady traffic reached 97.0%. With one slot, least-loaded placement beat fixed placement on timely responses/s in five of six burst pairs at each offered rate. With three slots under bursts the placement differences were small and mixed.

**At 28,000 arrivals/s the median hid two slow rounds.** With three slots, least-loaded placement had median goodput of 20,097/s, but individual rounds ranged from 10,353 to 21,155/s. One slot delivered 27,523 timely responses across the six rounds, more than the 26,670 with three. The slowest round by goodput also recorded 21.58 ms maximum producer lateness, 39.82 ms maximum worker queue delay and 7.59 ms maximum PHP wall time. These maxima can come from different requests. No evidence here identifies a single cause for the stalls. The two offered rates were measured separately. One-minute host load ranged from 12.1 to 51.2 in the first sweep and 32.2 to 38.9 in the second.

### 14,000 offered/s

| Burst | Q | Policy | Valid/s | Timely/s | Timely share | Rejected | Queue p99 | Scheduled p99 | Worst |
|---:|---:|:---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0 | fixed | 8,645 | 8,645 | 61.3% | 16,682 | 0.02 | 0.61 | 7.58 |
| 1 | 0 | least | 8,978 | 8,978 | 63.4% | 15,739 | 0.02 | 0.61 | 6.45 |
| 1 | 1 | fixed | 12,253 | 12,252 | 87.1% | 5,420 | 0.47 | 0.96 | 7.09 |
| 1 | 1 | least | 12,548 | 12,529 | 89.1% | 4,598 | 0.45 | 1.02 | 4.98 |
| 1 | 3 | fixed | 13,738 | 13,706 | 96.3% | 1,126 | 1.13 | 1.62 | 16.05 |
| 1 | 3 | least | 13,806 | 13,781 | 97.0% | 815 | 1.03 | 1.50 | 4.53 |
| 16 | 0 | fixed | 6,420 | 6,420 | 45.8% | 23,436 | 0.02 | 0.83 | 1.29 |
| 16 | 0 | least | 6,539 | 6,539 | 46.7% | 23,007 | 0.02 | 0.85 | 1.53 |
| 16 | 1 | fixed | 10,919 | 10,905 | 77.8% | 9,566 | 0.60 | 1.27 | 2.87 |
| 16 | 1 | least | 11,162 | 11,162 | 79.1% | 8,975 | 0.59 | 1.28 | 9.29 |
| 16 | 3 | fixed | 13,601 | 13,555 | 95.5% | 1,506 | 1.27 | 1.86 | 9.85 |
| 16 | 3 | least | 13,582 | 13,497 | 94.8% | 1,609 | 1.28 | 1.92 | 17.71 |

### 28,000 offered/s

| Burst | Q | Policy | Valid/s | Timely/s | Timely share | Rejected | Queue p99 | Scheduled p99 | Worst |
|---:|---:|:---|---:|---:|---:|---:|---:|---:|---:|
| 16 | 0 | fixed | 12,530 | 12,530 | 43.4% | 24,361 | 0.02 | 0.68 | 5.10 |
| 16 | 0 | least | 12,866 | 12,866 | 45.1% | 23,665 | 0.02 | 0.67 | 5.62 |
| 16 | 1 | fixed | 17,517 | 17,517 | 62.5% | 16,185 | 0.48 | 1.00 | 1.57 |
| 16 | 1 | least | 17,888 | 17,888 | 63.7% | 15,673 | 0.50 | 1.05 | 2.22 |
| 16 | 3 | fixed | 20,474 | 20,430 | 64.1% | 13,716 | 1.29 | 1.83 | 14.13 |
| 16 | 3 | least | 20,215 | 20,097 | 61.7% | 14,754 | 1.32 | 1.92 | 43.28 |

Across both sweeps, all 556,767 admitted requests validated, including 92,132 expected 409 responses. The remaining 220,833 offered slots comprised 204,576 capacity rejections, 14,510 busy clients and 1,747 stale arrivals. There were no producer pipe drops. Median worker CPU time ranged from 301 to 344 µs across configurations. Moving the first request affects placement only until the next session boundary. Waiting slots absorb short collisions at a cost in latency. These runs do not establish a universal queue size or a sustainable service rate.

## Workload

The [Python producer](admission.py) and [Rust receiver](../../examples/admission/main.rs) run in separate processes on the same host. After warmup, a producer sends fixed-size arrival records to a nonblocking pipe on an absolute monotonic schedule. It never waits for a response. Each pass shuffles the client IDs once. Each round uses the same seeded order across all configurations, reversing configuration order every other round. Each burst shares one deadline. Late sends retain their original deadlines.

The receiver owns the cookies, constructs requests and polls a bounded set of response tickets at each arrival. After EOF it drains accepted work. Each worker has one socket request in flight and up to Q waiting. The receiver caps outstanding tickets at workers × (1 + Q). Fixed placement maps client ID modulo worker count. Least-loaded placement uses the session API and makes a new choice only after a completed six-step cycle.

Each [client](../../examples/admission/client.rs) visits as a guest, logs in, visits a protected route, triggers an expected 409, logs out and checks that it is a guest again. Successive cycles alternate user identities. The driver validates every status, JSON body, visit count, identity, session rotation and fresh encrypted cookie envelope. Laravel verifies the CSRF token. A rejected slot leaves the client's next action unchanged. This means the same offered client order can yield slightly different action mixes. Inspect the six step counts in raw samples. The separate [isolation probe](auth.py) includes stale cookies and negative CSRF cases.

Each offered slot has exactly one outcome.

1. `dropped` if the producer's atomic pipe write would block.
2. `stale` if the receiver's admission check is more than 2 ms past the slot.
3. `busy` if that client still has an unresolved response.
4. `full` if no eligible capacity is available, including a saturated pinned owner.
5. `deadline_rejected` if a configured dispatch deadline has passed at submission.
6. `expired` if the writer drops a queued request before sending it.
7. `validated` after a successful admission and verified response. Any missing, malformed or unexpected response fails the run.

Scheduled latency runs from the intended slot to the complete response frame on the pool reader. It includes producer lateness, handoff, dispatch, queueing and execution. Time spent waiting for the next arrival to poll a completed ticket is excluded. Worker queue time runs from acceptance until the socket write begins. Worker wall and CPU measurements come from [auth.php](auth.php) after the first request line through writing the response. The driver checks counts per worker and excludes 18 warmup requests per process. Reported rates divide by the longer of the offered window and time through the last response. Goodput counts only validated responses within 2 ms of their original slot, including intentional 409s. Percentiles use nearest ranks on completed frames. Always read them alongside rejection counts.

This is a private loopback fixture with in-memory users and process-local array sessions. It excludes a public HTTP server, TLS, durable storage and cross-host networking. The producer uses short busy waits and shares host CPU with the receiver and workers. This six-step workload and bounded rejection policy differ from the [18-step paced study](cors.md) and the [closed-loop quote comparison](pool.md).

## Reproduce

Follow the [CORS build instructions](cors.md#reproduce) to produce the standalone executable with the current timed auth fixture. The generator creates its own private application key, state directories and shared extraction cache. It outputs JSON with every run, grouped medians, total outcomes, worker distribution, timing percentiles and host load. Only the Unix pool is supported.

```sh
cargo build --locked --release --example admission
cargo test --locked --test admission --example admission
python3 -B benchmarks/laravel/test_admission.py
python3 -B benchmarks/laravel/admission.py "$out/fast-vm" > "$out/paired.json"
python3 -B benchmarks/laravel/admission.py "$out/fast-vm" \
  --rate 28000 --bursts 16 > "$out/overload.json"
```

# Callable dispatch and private directory checks

**Result:** On one worker, both changes cut server time from 260.06 to 253.03 µs per request, a paired median saving of 6.01 µs. The private directory check still cost 20.06 µs. On eight standalone workers, timely throughput rose 2.0%, from 18,211 to 18,573/s.\
**Setup:** Shared macOS arm64 host, 16 logical CPUs, PHP 8.4.29, Laravel 13.46.0. Previous build `324f730`.\
**Status:** Current.

The [dispatch option](https://nwidart.github.io/phpc/guides/composer-builds/#callable-dispatch-and-request-patterns) specializes plain callable dependencies and single-pattern requests. The [authentication fixture](auth.php) independently combines read, write and search permission checks with POSIX access. Each request still clears the path cache, calls lstat and checks directory type, owner, mode and the original device and inode. A missing posix_access falls back to the three individual checks. No access result is cached.

## Single worker

The [driver](dispatch_cost.py) compares the original build at `324f730`, the new directory check alone and both changes. It runs all six permutations of the three builds in each of two passes. Each process discards an 18-request warmup and verifies 1,800 more requests with a fresh shared-memory owner. The 64,800 timed responses passed. These are warm reusable builds with Laravel 13.46.0 and PHP 8.4.29 on a shared 16-logical-CPU macOS arm64 host. One-minute load was 15.3–20.2.

Times in µs are medians of the six process medians. The last two columns show the combined build's median p95 and worst single request. Detailed instrumentation adds overhead and uses separate processes.

| Cost | Previous | Directory only | Both | Both p95 | Both max |
|---|---:|---:|---:|---:|---:|
| Server total | 260.06 | 263.19 | 253.03 | 283.02 | 655.63 |
| Directory check | 21.44 | 20.28 | 20.06 | 24.81 | 116.71 |
| Kernel handling | 194.84 | 197.59 | 189.77 | 215.88 | 525.00 |
| Termination | 25.73 | 25.98 | 25.45 | 27.31 | 78.54 |
| Callable arguments, detailed | 7.50 | 7.52 | 6.67 | 7.79 | 25.54 |
| CORS path matching, detailed | 11.54 | 11.54 | 10.31 | 11.69 | 50.04 |

The paired median total saving was 6.01 µs, with all six rounds favoring both changes over the original. The directory check itself saved 1.03 µs in paired comparisons and the directory-only build won three of six full-request comparisons. Adding dispatch saved 0.88 µs on argument resolution and 1.21 µs on CORS matching against the directory-only control. Those two figures are instrumented self times. The profiler measures from after receipt of the initial request line to completion of the response write.

## Standalone workers

The [paired load test](contention.py) used eight alternating rounds, eight workers, 64 clients, bursts of 16, three queue slots per worker, a 1 ms dispatch cutoff and a 2 ms response target. Each build received 57,600 offers at 28,000/s. All Laravel samples preceded synthetic lock tests. One-minute load was 11.9–16.7. Rates and percentiles are medians across rounds.

| Standalone VM | Timely/s | Validated | Within 2 ms | Unserved | Scheduled p99 | Worst |
|---|---:|---:|---:|---:|---:|---:|
| Previous | 18,211 | 37,130 | 37,097 | 20,470 | 1.47 ms | 6.99 ms |
| Both | 18,573 | 38,027 | 38,009 | 19,573 | 1.45 ms | 3.20 ms |

The combined build won six of eight rounds. The paired median difference was 273 timely responses/s. The change in the two medians was 2.0%. The producer dropped no records. The combined build had 4,566 busy-client refusals, 2,203 full queues, 63 deadline refusals and 12,741 expirations. These short, overloaded runs exclude startup, TLS and database traffic. They do not establish sustainable throughput.

## Reproduce

Use the [memory fixture setup](memory.md#reproduce) through the definition of `flags`. For the previous build use the same dependencies, flags and compiler without dispatch and the previous auth fixture. The memory handler did not change. Use private application copies and keep one System V owner at a time.

```sh
mkdir "$out/previous" "$out/current"
git show 324f730:benchmarks/laravel/auth.php > "$app/auth.php"
target/release/phpc build --composer --laravel-http="$flags" "$app/auth.php" "$out/previous/reusable"
target/release/phpc standalone --composer-vm --laravel-http="$flags" "$app/auth.php" "$out/previous/worker"
cp -R "$app" "$out/previous/stock"
cp "$bench/auth.php" "$app/"
target/release/phpc build --composer --laravel-http="$flags" "$app/auth.php" "$out/filesystem"
target/release/phpc build --composer --laravel-http="$flags,dispatch" "$app/auth.php" "$out/current/reusable"
target/release/phpc standalone --composer-vm --laravel-http="$flags,dispatch" "$app/auth.php" "$out/current/worker"
mv "$app" "$out/current/stock"
python3 -B "$bench/check_directory.py" "$out/current/stock/auth.php" "$out/current/worker"
python3 -B "$bench/dispatch_cost.py" "$out/previous/reusable" "$out/filesystem" "$out/current/reusable" > "$out/dispatch.json"
python3 -B "$bench/contention.py" "$out/previous" "$out/current" --rounds 8 --separate > "$out/pool.json"
```

The [directory checks](check_directory.py) cover file and memory workers, replacement, symlink substitution, removal, permission changes and an ACL denial at unchanged mode on macOS. A new process verifies the rejected request never incremented the session. The [closure probe](check_closures.php) checks live bindings, attributes, argument order, defaults, errors and identity changes. The [request probe](check_request.php) covers encoded paths, wildcards, live host and query changes, multiple patterns and overrides. Three guest requests produced the same six dependency and 24 pattern traces on reusable and standalone builds. Both controls emitted none.

# Laravel request creation, response headers and transport

**Result:** The wire helpers cut request creation from 2.422 to 1.831 µs and header serialization from 2.537 to 1.645 µs. Whole-request gains were small: sequential TCP throughput improved 6.2% in the first run and 0.7% in the repeat. Keeping two requests in flight raised throughput 51% over sequential TCP, at about 100 µs more median latency.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0, Symfony HttpFoundation 8.2.1.\
**Status:** Current.

The [wire option](https://nwidart.github.io/phpc/guides/composer-builds/#http-headers) generates three native header helpers. The [driver](transport.py) varies the compiler flags independently from the way a client sends requests. Both builds enabled `actions,session,cookies,history,transients,routes`. Only the candidate added `wire`.

## What changed

Request construction and header formatting improved in every isolated pair. Together they saved about 1.4 µs. The effect on whole requests was much smaller and varied between runs. On sequential loopback TCP, throughput improved 6.2% in the first run and 0.7% in the repeat. The measurements do not support attributing the entire first-run gain to header processing.

The largest repeatable throughput gain came from **keeping two independent requests in flight**. With the candidate this raised throughput by 51% over sequential TCP in both runs, while increasing median latency by about 100 µs. The same effect occurred on the reference. The worker still handles one request at a time. This scheduling change lets it start the next request while the client reads and checks the previous response. Sending four together added more waiting behind earlier requests and produced lower throughput than the rolling pair.

For single-request latency the Unix socket pair did best. This is a local IPC comparison with the same HTTP messages. It excludes any network-facing proxy. Neither the two-request window nor the socket pair is enabled by the compiler flag.

## Measurements

The [isolated workload](headers.php) uses reusable builds to create a Laravel GET with two synthetic cookies, then repeatedly formats a fixed JSON response header bag with two cookies. Each operation runs 30,000 times per process. Times below are µs per operation across 16 process means. With this sample count nearest-rank p95 is the maximum. All 32 pairs per operation across both runs favored the candidate.

| Operation | First reference median / p95 | First wire median / p95 | Repeat reference median / p95 | Repeat wire median / p95 |
|---|---:|---:|---:|---:|
| Request creation | 2.422 / 2.510 | 1.831 / 1.892 | 2.371 / 2.404 | 1.806 / 1.901 |
| Header serialization | 2.537 / 2.828 | 1.645 / 1.706 | 2.481 / 2.535 | 1.620 / 1.653 |

The [standalone fixture](transport.php) has four returning clients with independent encrypted session and XSRF cookies on one inherited connection. Each 20-request cycle includes seven controller quotes, four late static matches, seven valid SKU and enum bindings, one invalid enum and one missing route. It uses 128 extra live routes, array sessions and no database. Each worker warms up for 24 requests. The driver validates every status, JSON body, length and cookie set. The worker checks session identity and token continuity, then clears the in-memory session after saving it. The fixture accepts only the scheduled GETs. It is not a general HTTP server.

Each run alternated build order for 16 pairs per mode and rotated mode order. The first run used 800 measured requests per process and the repeat used 1,200. All 256,000 timed socket requests passed. One-minute load moved from 12.56 to 9.08 in the first run and from 8.58 to 8.11 in the repeat. Throughput includes client-side validation and preparing the next message. Individual latency in µs runs from send to body read, including queueing for requests in the same window. Wins compare the candidate's total time with the reference in the same mode and round.

| First run | Reference req/s | Wire req/s | Wins | Reference median / p95 / max (µs) | Wire median / p95 / max (µs) | Over 2 ms, ref / wire |
|---|---:|---:|---:|---:|---:|---:|
| Sequential TCP | 2,761 | 2,931 | 14/16 | 337.1 / 462.0 / 9,619.2 | 324.5 / 416.0 / 2,991.2 | 8 / 2 |
| Sequential Unix | 3,478 | 3,494 | 6/16 | 269.7 / 341.6 / 6,247.4 | 267.7 / 346.4 / 4,255.8 | 4 / 2 |
| TCP rolling pair | 4,419 | 4,434 | 9/16 | 425.5 / 579.0 / 5,222.8 | 421.2 / 582.4 / 8,761.3 | 4 / 4 |
| TCP burst of four | 3,872 | 3,885 | 9/16 | 710.4 / 1,086.6 / 10,280.8 | 705.6 / 1,094.0 / 8,540.9 | 8 / 14 |

| Repeat | Reference req/s | Wire req/s | Wins | Reference median / p95 / max (µs) | Wire median / p95 / max (µs) | Over 2 ms, ref / wire |
|---|---:|---:|---:|---:|---:|---:|
| Sequential TCP | 2,943 | 2,965 | 11/16 | 323.0 / 414.8 / 9,740.1 | 319.8 / 406.8 / 7,680.4 | 4 / 7 |
| Sequential Unix | 3,500 | 3,607 | 10/16 | 265.0 / 340.1 / 9,844.4 | 261.2 / 322.3 / 5,016.0 | 12 / 4 |
| TCP rolling pair | 4,420 | 4,480 | 14/16 | 428.0 / 574.1 / 6,174.3 | 423.0 / 560.6 / 7,541.4 | 8 / 5 |
| TCP burst of four | 3,962 | 4,022 | 10/16 | 702.2 / 1,056.6 / 10,934.8 | 695.0 / 1,044.1 / 7,238.6 | 20 / 5 |

## Worker phases

Independent instrumented runs collect 1,000 additional requests per mode and build after the throughput runs. These are medians in µs from the repeat. The first read includes waiting for the client and reading the request line. Parsing checks that line, reads the remaining headers and decodes the cookie pairs. Request creation includes Symfony's URL and header processing. Handling includes producing the body and running middleware. Reset checks and clears session state. Serialization gets the body, sets its length and assembles the status, headers and body. Active time excludes the first read and includes all phases through writing the response.

| Mode | Build | First read | Parse | Create | Handle | Terminate | Reset | Serialize | Write | Active |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Sequential TCP | Reference | 70.94 | 1.96 | 5.54 | 176.21 | 30.12 | 1.12 | 5.38 | 4.17 | 226.42 |
| Sequential TCP | Wire | 108.33 | 1.92 | 4.75 | 172.06 | 29.62 | 1.12 | 4.08 | 6.25 | 220.40 |
| Sequential Unix | Reference | 54.96 | 1.88 | 5.75 | 169.79 | 28.25 | 1.08 | 5.17 | 1.96 | 214.56 |
| Sequential Unix | Wire | 56.46 | 1.92 | 4.79 | 174.44 | 29.08 | 1.12 | 4.12 | 2.21 | 219.08 |
| TCP rolling pair | Reference | 1.79 | 1.60 | 5.23 | 170.54 | 29.19 | 1.08 | 5.25 | 6.29 | 219.38 |
| TCP rolling pair | Wire | 1.71 | 1.50 | 3.96 | 165.58 | 27.85 | 1.08 | 3.88 | 6.08 | 212.15 |
| TCP burst of four | Reference | 0.17 | 1.75 | 5.88 | 178.10 | 29.92 | 1.12 | 5.29 | 4.29 | 227.50 |
| TCP burst of four | Wire | 0.17 | 1.75 | 4.75 | 173.65 | 29.35 | 1.12 | 4.00 | 5.73 | 220.92 |

The first read includes client work, transport and scheduling. It varies considerably between processes. The median for a burst of four hides the wait at every fourth request. The candidate's mean first-read duration in the repeat was 22.95 µs for bursts and 2.11 µs for rolling pairs. Phase medians do not sum to the median total. These single diagnostic processes should not be used to infer changes to unrelated kernel code.

## Reproduce

Use the [framework setup](../../examples/frameworks/README.md), macOS standalone tools and Python 3.9+. Set `app` to a clean Laravel fixture. Run from the repository root.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
bench=benchmarks/laravel
cp -R "$app" "$out/site"
cp "$bench/transport.php" "$out/site/"
flags=actions,session,cookies,history,transients,routes
for mode in base candidate; do
    if [ "$mode" = candidate ]; then flags="$flags,wire"; fi
    target/release/phpc build --composer --laravel-http="$flags" "$app/request.php" "$out/$mode"
    target/release/phpc standalone --composer-vm --laravel-http="$flags" \
        "$out/site/transport.php" "$out/vm-$mode"
done
mv "$out/site" "$out/hidden"
python3 "$bench/transport.py" "$app" "$out/base" "$out/candidate" \
    "$out/vm-base" "$out/vm-candidate" > "$out/first.json"
python3 "$bench/transport.py" "$app" "$out/base" "$out/candidate" \
    "$out/vm-base" "$out/vm-candidate" --cycles 60 > "$out/repeat.json"
~~~

The variable-root includes produce two discovery warnings. Both bootstrap files are packaged. VM processes run with an empty PATH. Before timing, the driver compares [51 request cases](check_request.php) and [20 serialization cases](check_wire.php) with stock PHP. It checks the isolated output digest, native call counts and VM module traces separately. The JSON includes raw samples, per-mode statistics, phase timings and the failure flag. A nonzero exit invalidates the run.

# Laravel middleware dispatch and closure creation

**Result:** The lazy pipeline cut isolated dispatch cost most on short circuits: an eight-step chain stopped at the first middleware took 1.333 µs vs 2.133 µs. Full in-process requests showed no convincing throughput change (−0.07% reusable, +0.37% standalone). Over loopback TCP, throughput fell 2.24% and 0.26% in two runs, with more stalls above 2 ms.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, Laravel 13.46.0. Reference transients build at `925fde0`.\
**Status:** Current.

The [pipeline option](https://nwidart.github.io/phpc/guides/composer-builds/#lazy-routing-pipeline) replaces Laravel's eager reduction for eligible class-name lists. A native guard checks the list. Generated PHP handles the first step inline and creates each downstream closure on demand. The full quote route builds 15 pipeline closures across its two lists, down from 19. An eight-step chain stopped at the first middleware builds one instead of ten. Counts refer to Laravel's reducer, middleware wrappers and destination wrapper. They exclude the destination supplied by the caller and any closures created inside middleware.

The reference is the [transients build](transients.md) at `925fde0`. The candidate adds `pipeline`. Both use PHP 8.4.29 NTS and Laravel 13.46.0 on macOS arm64 with 16 logical CPUs. These are warm measurements. Compare builds within each experiment. There is one worker, no database and an array session backend.

## Isolated dispatch and CORS

The [driver](pipeline.py) alternates build order, rotates cases and runs 20 pairs of processes per case. Each process warms up for 100 iterations and times 5,000 more. Timings in µs summarize process means. Load moved from 13.94 to 8.88. All 200 timed processes passed.

| Case | Reference median | Candidate median | Reference p95 | Candidate p95 | Reference max | Candidate max | Wins |
|---|---:|---:|---:|---:|---:|---:|---:|
| Two steps, full | 2.810 | 2.552 | 2.972 | 2.659 | 3.020 | 2.686 | 20/20 |
| Two steps, stop at first | 1.561 | 1.306 | 1.638 | 1.373 | 1.656 | 1.375 | 20/20 |
| Eight steps, full | 10.603 | 9.965 | 12.018 | 10.528 | 12.473 | 11.903 | 19/20 |
| Eight steps, stop at first | 2.133 | 1.333 | 2.253 | 1.400 | 2.259 | 1.422 | 20/20 |
| CORS preflight | 56.862 | 56.112 | 59.043 | 58.089 | 59.812 | 59.578 | 15/20 |

The [isolated cases](pipeline.php) use fresh routing pipelines, live class resolution, a reused request and checked call order. The median cost of adding six unvisited steps fell from 0.547 to 0.015 µs by paired subtraction. This estimate includes list validation and teardown. The [CORS case](preflight.php) times request creation, handling and termination for `OPTIONS /api/quote`. HandleCors returns 204 at the fourth global step. The driver checks headers, body, session absence and that no route ran. Its median dropped 1.3%.

## Full requests

The [in-process comparison](paired.py) ran 20 alternating pairs of 1,000 warm JSON requests per build and runtime. It includes request creation, handling, termination and clearing the array session for a fresh client. Load moved from 8.48 to 7.64. All 80,000 timed requests passed. Times in µs summarize process means.

| Runtime | Reference median / p95 / max | Candidate median / p95 / max | Paired median saved | Wins | Throughput change |
|---|---:|---:|---:|---:|---:|
| Reusable | 196.49 / 202.28 / 209.39 | 197.18 / 210.07 / 210.48 | 1.74 | 12/20 | −0.07% |
| Standalone VM | 182.86 / 188.36 / 195.45 | 180.09 / 192.83 / 194.89 | 1.30 | 11/20 | +0.37% |

Paired savings are the median of within-round differences. Throughput uses the mean across all rounds. Neither runtime shows a convincing throughput improvement.

The [loopback test](loopback.py) alternated two returning clients with distinct encrypted cookie jars on one persistent HTTP/1.1 connection per process. Each run used 20 pairs of 1,000 requests after four warmups. The first run had more long stalls with the candidate, so we repeated the same comparison. All 80,000 timed requests across the two runs passed. Latency in µs is measured per request from send through body read. Throughput includes client validation and cookie handling.

| Run | Build | Median | p95 | Max | Over 2 ms | Requests/s |
|---|---|---:|---:|---:|---:|---:|
| First | Reference | 312.96 | 382.96 | 5,329 | 6 | 3,067 |
| First | Candidate | 312.25 | 407.04 | 10,327 | 19 | 2,998 |
| Repeat | Reference | 301.33 | 348.42 | 6,653 | 1 | 3,212 |
| Repeat | Candidate | 304.63 | 344.50 | 6,632 | 4 | 3,203 |

The candidate won 11/20 pairs in the first run and 9/20 in the repeat. One-minute load moved from 7.59 to 6.66 and from 11.00 to 9.43 respectively. Throughput fell 2.24% and 0.26%. Both runs had more stalls above 2 ms with the candidate. Their cause is unresolved. Keep the option experimental. The most consistent benefit was avoiding work for unvisited middleware. The quote route traverses both lists fully.

## Reproduce

Use the [framework setup](../../examples/frameworks/README.md), macOS standalone tools and Python 3.9+. Set `app` to the clean Laravel fixture. Run from the repository root.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
compiler=target/release/phpc
bench=benchmarks/laravel
cp -R "$app" "$out/worker-app"
cp "$bench/worker.php" "$out/worker-app/"
for mode in transients pipeline; do
    flags=actions,session,cookies,history,transients
    if [ "$mode" = pipeline ]; then flags="$flags,pipeline"; fi
    "$compiler" build --composer --laravel-http="$flags" "$app/request.php" "$out/$mode"
    "$compiler" standalone --composer-vm --laravel-http="$flags" "$app/request.php" "$out/vm-$mode"
    "$compiler" standalone --composer-vm --laravel-http="$flags" "$out/worker-app/worker.php" "$out/worker-$mode"
done
mv "$out/worker-app" "$out/source-unavailable"
python3 "$bench/pipeline.py" "$out/transients" "$out/pipeline" --expect-lazy \
    --rounds 20 --iterations 5000 > "$out/pipes.json"
python3 "$bench/paired.py" --stock "$app" --transients "$out/transients" "$out/vm-transients" \
    --pipeline "$out/pipeline" "$out/vm-pipeline" > "$out/full.json"
python3 "$bench/loopback.py" --vm-pair "$out/worker-transients" "$out/worker-pipeline" \
    --compare-pipeline --rounds 20 > "$out/tcp.json"
~~~

The worker's two variable-root includes produce discovery warnings. Both bootstrap files are packaged. The VM runs use an empty PATH. Separate trace runs check the exact number and order of closure creations, including the 8-step global and 7-step route pipelines. The [stock PHP comparison](check_pipeline.php) exercises escaped and repeated continuations, changes to bindings and methods, references, transactions, response conversion, errors, finally callbacks and release of pipeline state at depths 1, 8, 16 and 17. Lists above 16 use Laravel's existing reduction.

# Warm Laravel quote requests

The guarded DI build reached 4,045 requests/s on the full Laravel PHP web route. That is a 5.8% gain over the matched VM control. Go handled 9.6 times as many requests and Rust handled 13.7 times as many under their respective framework defaults. The middleware diagnostic below shows why a faster service call alone has limited impact.

## Reproduce

Use the [framework prerequisites](../../examples/frameworks/README.md), macOS standalone tools and Python 3.9+. The optional Go and Rust harnesses came from the earlier Laravel comparison. Their dependency locks select framework versions 0.4.0. Use Go 1.27 and Rust 1.99 to reproduce these builds. For PHP-only runs omit the peer builds and both peer flags.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
target/release/phpc build --composer "$app/request.php" "$out/control"
target/release/phpc build --composer --laravel-di "$app/request.php" "$out/di"
target/release/phpc standalone --composer-vm "$app/request.php" "$out/vm"
target/release/phpc standalone --composer-vm --laravel-di "$app/request.php" "$out/vm-di"
(cd benchmarks/laravel/go && go build -mod=readonly -o "$out/go" .)
cargo build --release --locked --manifest-path benchmarks/laravel/rust/Cargo.toml --target-dir "$out/peer"
python3 benchmarks/laravel/compare.py --stock "$app" --control "$out/control" --di "$out/di" \
    --vm "$out/vm" --vm-di "$out/vm-di" --go "$out/go" --rust "$out/peer/release/quote" \
    --rounds 20 --requests 1000 --phase-rounds 6 > "$out/requests.json"
python3 benchmarks/laravel/middleware.py "$out/di" > "$out/middleware.json"
~~~

The [runner](compare.py) rotates and reverses the order, warms each process with one request and measures the next 1,000 sequential GETs to `/quote`. It validates status on each request and the final JSON outside the timer. Wall times are separate. Check `failed` before using samples. Native and VM traces, DI hits and [container differential checks](check.php) run separately from timed samples. State is private to each variant and keys are generated at runtime. The standalone programs run with an empty PATH. See the [startup comparison](../compact.md) for unpacking and verification.

All variants run in process, without sockets or a database. The three PHP paths use Laravel 13.46.0 on PHP 8.4.29 NTS with JIT off. PHP constructs a request, runs the HTTP kernel and calls terminate. The application middleware sets EUR, Laravel resolves an injected pricing service and the controller returns JSON. The [Go harness](go/main.go) uses an HTTP recorder. The [Rust harness](rust/src/main.rs) invokes its router in memory and reads the final response body after timing. Both peers invoke pricing directly. Their default middleware, container use, termination and response handling differ. These figures compare implementations of the route, not language ceilings or production server throughput.

## Matched run on macOS arm64

20 processes per variant. Throughput divides 20,000 by the sum of warm seconds. Each latency sample is the mean per request in one process. P95 is the second slowest process mean. These are not individual request tail latencies. One-minute load averaged 49.46 at the start and 34.02 at the end on 16 logical CPUs. All 140 timed processes passed.

| Build | Requests/s | Median µs | P95 µs | Max µs |
|---|---:|---:|---:|---:|
| PHP stock | 3,642 | 275.37 | 281.38 | 290.39 |
| PHP reusable | 3,673 | 271.44 | 282.17 | 285.22 |
| PHP reusable + DI | 3,842 | 260.58 | 266.54 | 271.33 |
| PHP standalone VM | 3,823 | 260.39 | 270.22 | 283.92 |
| PHP standalone VM + DI | 4,045 | 244.79 | 264.01 | 264.88 |
| Go | 38,849 | 25.92 | 27.27 | 27.30 |
| Rust | 55,463 | 17.93 | 18.89 | 18.90 |

DI won 20 of 20 reusable pairs and 18 of 20 VM pairs. Both VM builds loaded 367 bytecode modules in the preflight. Two native methods ran per request. A separate 1,000-request check for each of JSON and Blade also observed the expected 2,000 native calls per process and the expected final body.

### Container and middleware costs

An Xdebug call-count profile of 30 warm stock requests found 65 Application make calls and 32 container builds per request. Instrumented timings are too intrusive to use as throughput estimates. The DI trace difference between two and three JSON requests in the standalone showed 19 fast instance lookups and 27 constructor plan hits for the extra request. Plans store dependency names and read live instances. They do not reuse transient objects.

In six separate [phase runs](profile.php), the median reusable control spent 5.13 µs creating the request, 211.70 µs handling it and 57.53 µs terminating it. With DI these medians were 5.12, 203.35 and 52.52 µs. Each phase is measured separately and the diagnostic checks every response body.

The [middleware diagnostic](middleware.py) changes the middleware stack **only in disposable benchmark processes** after initial boot. All cases retain the router, application currency middleware, controller, injected service and kernel termination. The script checks the effective stack and every response. Twelve samples of 1,000 requests per case passed, with one-minute load from 21.13 to 19.63. P95 equals the maximum for 12 samples.

| Reusable DI build | Create µs | Handle µs | Terminate µs | Total median µs | Maximum mean µs |
|---|---:|---:|---:|---:|---:|
| Full web route | 5.32 | 215.13 | 54.25 | 274.92 | 293.37 |
| Omit the web group | 5.06 | 112.79 | 40.26 | 158.24 | 176.27 |
| Omit global middleware | 5.10 | 150.90 | 31.25 | 187.23 | 231.86 |
| Application middleware only | 4.61 | 51.80 | 15.47 | 72.02 | 75.22 |

The full route has eight global and six web middleware in addition to the application middleware. The web group includes session, cookies, view errors, request forgery protection and route bindings. Removing that group changes behavior even when this particular JSON output is unchanged. The elapsed differences are diagnostic and need not be additive. The compiler preserves the full stack. Profile the web group and repeated middleware construction and termination before deciding what to lower next.

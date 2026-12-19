# Warm Laravel quote requests

**Result:** On the full web route the standalone VM with `--laravel-http` reached 4,419 warm requests/s, vs 4,107 with DI alone and 3,814 for the ordinary VM build. The Go and Rust harnesses still ran 8.3× and 12.6× as many requests per second, with a different request lifecycle. Over loopback TCP the HTTP build reached 2,453 requests/s vs 2,297 for stock PHP.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS with JIT off, Laravel 13.46.0. Optional Go 1.27 and Rust 1.99 peer harnesses.\
**Status:** Current.

A [later re-run](../rerun-2026-12-18.md) repeated the headline measurements on this page at `b94f892`.

The native helper resolves middleware names. Laravel still executes the middleware and kernel termination.

The [controller injection and session comparison](specializations.md) tests two further options against this HTTP baseline, including individual request timings with returning clients. The [cookie and URL history comparison](cookies.md) measures the next two options and exercises the standalone VM over loopback. The [transient service comparison](transients.md) measures repeated construction during dispatch and kernel termination with those options enabled. The [pipeline comparison](pipeline.md) covers full chains, short circuits, a CORS preflight and the quote route. The [mixed route comparison](routes.md) measures matching, parameter binding and exception handling with live and compiled route collections. The [transport benchmark](transport.md) compares header processing, local sockets and HTTP/1.1 request scheduling with four returning clients.

The [persistent worker pool](pool.md) compares standalone PHP, stock PHP, Go and Rust over the same loopback transport at 1–16 workers. A separate returning-client sweep checks Laravel session continuity and measures the cost of queueing.

## Reproduce

Use the [framework prerequisites](../../examples/frameworks/README.md), macOS standalone tools and Python 3.9+. The optional Go and Rust harnesses came from the earlier Laravel comparison. Their dependency locks select framework versions 0.4.0. Use Go 1.27 and Rust 1.99 to reproduce these builds. For PHP-only runs omit the peer builds and both peer flags.

~~~sh
cargo build --release --locked
out=$(mktemp -d)
examples/frameworks/setup.sh "$out/projects"
app="$out/projects/laravel"
# The harnesses prove native dispatch through the fixture's one-line Pricing
# wrappers, which the default scalar cost rule leaves in Zend.
export PHPC_COST_MODEL=0
target/release/phpc build --composer "$app/request.php" "$out/control"
target/release/phpc build --composer --laravel-di "$app/request.php" "$out/di"
target/release/phpc build --composer --laravel-http "$app/request.php" "$out/http"
target/release/phpc standalone --composer-vm "$app/request.php" "$out/vm"
target/release/phpc standalone --composer-vm --laravel-di "$app/request.php" "$out/vm-di"
target/release/phpc standalone --composer-vm --laravel-http "$app/request.php" "$out/vm-http"
(cd benchmarks/laravel/go && go build -mod=readonly -o "$out/go" .)
cargo build --release --locked --manifest-path benchmarks/laravel/rust/Cargo.toml --target-dir "$out/peer"
python3 benchmarks/laravel/compare.py --stock "$app" --control "$out/control" --di "$out/di" \
    --http "$out/http" --vm-http "$out/vm-http" \
    --vm "$out/vm" --vm-di "$out/vm-di" --go "$out/go" --rust "$out/peer/release/quote" \
    --rounds 20 --requests 1000 --phase-rounds 8 > "$out/requests.json"
python3 benchmarks/laravel/loopback.py --stock "$app" --di "$out/di" --http "$out/http" > "$out/loopback.json"
python3 benchmarks/laravel/layers.py "$out/http" --requests 500 > "$out/layers.json"
python3 benchmarks/laravel/middleware.py "$out/di" > "$out/middleware.json"
~~~

The [runner](compare.py) rotates and reverses the order, warms each process with one request and measures the next 1,000 sequential GETs to `/quote`. It validates status on each request and the final JSON outside the timer. Wall times are separate. Check `failed` before using samples. Native and VM traces, DI hits and [container differential checks](check.php) run separately from timed samples. State is private to each variant and keys are generated at runtime. The standalone programs run with an empty PATH. See the [startup comparison](../compact.md) for unpacking and verification.

All variants in compare.py run in process, without sockets or a database. The three PHP paths use Laravel 13.46.0 on PHP 8.4.29 NTS with JIT off. PHP constructs a request, runs the HTTP kernel and calls terminate. The application middleware sets EUR, Laravel resolves an injected pricing service and the controller returns JSON. The [Go harness](go/main.go) uses an HTTP recorder. The [Rust harness](rust/src/main.rs) invokes its router in memory and reads the final response body after timing. Both peers invoke pricing directly. Their default middleware, container use, termination and response handling differ. These figures compare implementations of the route, not language ceilings or production server throughput.

## Matched HTTP specialization run on macOS arm64

The in-process driver sends no incoming cookies. Laravel's array session store merges each load into the previous attributes. In the earlier fixture, different session IDs could reuse the previous CSRF token. The driver now clears the store's in-memory attributes after saving and terminating each request. All PHP variants below use that reset. The fixture still has an array backend, no database and only one route. Keep comparisons within a run.

All 180 timed processes passed, with 20,000 warm requests per variant. One-minute load moved from 24.72 to 24.34 on 16 logical CPUs. These percentiles summarize **process means**. Each VM variant loaded 367 compiled modules in preflight.

| Build | Requests/s | Median µs | P95 µs | Max µs |
|---|---:|---:|---:|---:|
| PHP stock | 3,663 | 269.17 | 288.42 | 300.21 |
| PHP reusable | 3,636 | 276.96 | 287.18 | 294.85 |
| PHP reusable + DI | 3,813 | 260.78 | 274.03 | 282.43 |
| PHP reusable + HTTP | 4,112 | 239.86 | 253.72 | 255.60 |
| PHP standalone VM | 3,814 | 258.86 | 276.15 | 276.41 |
| PHP standalone VM + DI | 4,107 | 238.72 | 259.01 | 268.15 |
| PHP standalone VM + HTTP | 4,419 | 222.66 | 236.59 | 240.61 |
| Go | 36,846 | 26.53 | 30.60 | 34.52 |
| Rust | 55,555 | 17.76 | 19.07 | 19.17 |

HTTP beat DI in all 20 pairs for both packaging modes. Eight separate phase runs of the reusable builds put median handling at 206.54 µs with DI and 197.88 µs with HTTP. Termination fell from 53.31 to 46.33 µs. Request construction measured 5.14 µs in both. Phase timings include the session reset in termination. The Go and Rust harnesses still ran 8.3× and 12.6× as many requests per second as the fastest PHP build, with the lifecycle differences described above.

The [middleware checks](check_middleware.php) compare stock and reusable outputs for group and alias edits, changing priorities, inherited order, exclusions, parameters, references, closures, exceptions, short circuits and a late binding between dispatch and termination. [Cookie checks](check_cookies.php) cover fresh, returning and invalid cookies. The driver requires exact native trace counts in separate processes, including the cold Laravel sort and the native resolutions on every subsequent dispatch and termination. Pass neither HTTP flag to run earlier builds without those proofs.

### Persistent HTTP/1.1 over loopback

The [loopback client](loopback.py) gives a [single PHP worker](worker.php) a connected TCP socket on stdin and stdout. It closes the ephemeral listener before PHP starts. This fixed-protocol test adapter accepts only the generated GET requests. It exercises Laravel with an array session store and two alternating cookie jars. Each client must keep its own session ID and CSRF token. Every response must have the expected status, JSON body and two cookies. Both DI and HTTP run from reusable builds. The standalone, Go and Rust harnesses were only timed in process.

Each of 12 rounds per variant used a fresh worker, four untimed requests and 1,000 sequential warm requests over one connection. All 36 processes passed. Throughput includes client-side checks. **Individual request** latency runs from send to full body read, including HTTP header parsing. Load moved from 25.56 to 21.64. HTTP won 11 of 12 pairs against DI and all 12 against stock PHP.

| Build | Requests/s | Median µs | P95 µs | Max µs |
|---|---:|---:|---:|---:|
| PHP stock | 2,297 | 414.00 | 560.25 | 3,347.33 |
| PHP reusable + DI | 2,331 | 406.04 | 558.79 | 1,775.96 |
| PHP reusable + HTTP | 2,453 | 387.44 | 525.29 | 1,018.50 |

This includes incoming cookie decryption and outgoing response serialization as well as transport and client costs. Subtracting the in-process times would not isolate network overhead. The test covers a single route, two known clients, no concurrent requests, no TLS and no database. A general worker still needs isolation checks for application singletons, authentication, scoped bindings, queued cookies and failures.

### Session and cookie cost controls

The [layer driver](layers.py) varies the web middleware in disposable PHP processes, including some **unsafe experimental controls** with plaintext cookies or disabled forgery protection. None of these omissions are compiler optimizations. [Checks](layers.php) validate the selected stack, response, session saves and actual cookie values after decryption. Incoming requests have no cookies. In these phase measurements the reset is counted at the start of the next request.

All 144 processes passed on the HTTP reusable build, with 12 rounds of 500 requests per case and load from 21.64 to 20.40. The full route took a median 238.71 µs per request across processes. P95 and max were both 247.16 µs. Paired median differences below overlap.

| Experiment | Difference µs |
|---|---:|
| Remove the web group | 103.47 |
| Remove session, shared view errors and forgery middleware | 84.54 |
| Isolate session startup, URL tracking and save without a cookie vs empty web group | 38.88 |
| Exempt both cookies from encryption | 15.20 |
| Remove route model substitution on this parameter-free route | 9.56 |
| Add one plaintext cookie to the isolated session case | 5.36 |

The next useful profile is inside session startup, URL tracking and save. Retain the encrypted cookies, token separation and termination proofs when testing changes.

## Earlier DI comparison on macOS arm64

These historical measurements predate the session reset and the HTTP option. Reproduce the earlier workload from commit `96bdd09`.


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

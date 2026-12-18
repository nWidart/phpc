# php-hybrid

A Rust prototype that compiles integer functions and loops over counters or PHP arrays to checked native code and leaves dynamic execution to Zend. You can run a source tree, build a reusable PHP entry with a native extension, package compiled Zend modules, or create a standalone macOS or Linux CLI.

## Try it

Tested on macOS arm64 with PHP CLI 8.4.29 and 8.3.38, and Debian 12 arm64 with PHP 8.4.29. Use Rust 1.99, PHP NTS, matching `php-config` and a C compiler. The CLI uses `php -n` and requires the tokenizer in that mode. Make sure `cc` can find the SDK. Bundle tests also need OPcache. Install Composer 2 for the offline autoload test.

~~~sh
cargo build --release
php -n examples/demo.php
target/release/phpc inspect examples/demo.php
PHPC_TRACE=1 target/release/phpc run examples/demo.php
cargo test --locked
~~~

Both the direct call and dynamically selected multiply print 42. The last call overflows. Zend evaluates the original expression and enforces the declared return type. Set `PHPC_TRACE` before launch to see dispatch on stderr.

~~~text
phpc_native_0 native
phpc_native_1 native
phpc_native_0 fallback
~~~

## Package a Composer application without PHP source

On macOS or Linux, [prepare the embedded toolchain](docs/embedded.md), inspect the installed project and build the entry, Composer loader, application and vendor PHP as compiled Zend modules. The executable also contains native code for eligible functions, the CLI runtime and resources. Run the [source-free guide](docs/source-free.md) with the Symfony Console fixture or your own installed application.

~~~sh
target/release/phpc audit path/to/console.php
target/release/phpc standalone --embedded --composer path/to/console.php target/my-command
~~~

PHP and PHTML views compile directly. The [template guide](examples/templates/README.md) shows how to precompile Laravel Blade views and verify the moved application. Unsupported source-bearing files and unprepared templates block strict builds. Review audit warnings and use an optional [resource policy](docs/source-free.md#select-extensionless-scripts-and-omit-unused-resources) for specific extensionless PHP commands or unused documentation and generator stubs. Dynamic resource discovery and source inspection have limits. The embedded program loads modules from memory. The alternative [macOS launcher](docs/standalone.md) extracts a private cache on startup.

## Try a JSON checkout

The [checkout CLI](examples/checkout/README.md) applies bulk pricing, an order discount and a free shipping threshold. For orders matching the inferred schema, one native call reads JSON, checks the order, prices the cart and encodes a JSON line containing the total in cents. The reader validates and skips unused properties, including nested metadata. Other inputs run the original PHP body, including its validation and error handling.

~~~sh
target/release/phpc inspect examples/checkout/checkout.php
PHPC_TRACE=1 target/release/phpc run examples/checkout/checkout.php < examples/checkout/order.json
~~~

The sample prints `{"total_cents":5359}` and traces `phpc_native_3 native` once. For a stream of orders, use one process and supply one JSON object per line.

~~~sh
target/release/phpc run examples/checkout/checkout.php --batch < examples/checkout/orders.ndjson
~~~

Each order gets one response in input order. Invalid records produce a line-numbered error and processing continues. For large batches, redirect a file to stdin or send multiple records per write. Add `--buffered` after `--batch` to group output into 64 KiB blocks. Keep the default for clients that wait for each response. See the [batch protocol](examples/checkout/README.md#batch-mode) and [output measurements](benchmarks/checkout/output.md).

## Try Symfony and Laravel

The [framework fixtures](examples/frameworks/README.md) install Symfony Console with dependency injection and a Laravel application with an Artisan command list, a JSON route and a Blade view. The [Composer build](docs/composer.md) discovers the installed dependency tree from the entry and Composer metadata, then compiles eligible application methods across files. Framework and vendor code normally run in Zend. Laravel 13.46.0 and [four verified 13.48.0 source trees](benchmarks/laravel/revisions.md) have two opt-in modes. [Dependency injection](docs/composer.md#experimental-laravel-dependency-injection) accelerates repeated service resolution. [HTTP mode](docs/composer.md#experimental-laravel-http) includes those changes and compiles common middleware lists to native code. Use `--laravel-http=actions,session` to also generate controller argument plans and specialize session cookie expiry and empty flash data. Append `,cookies,history` for [native encrypted payload JSON and direct URL history writes](docs/composer.md#cookie-encoding-and-url-history). Append `,transients` to [reduce container work during dispatch and termination](docs/composer.md#transient-services-and-middleware-termination). The [pipeline option](docs/composer.md#lazy-routing-pipeline) creates middleware continuations on demand. The [routes option](docs/composer.md#route-matching) reduces repeated path decoding and method lookup work on larger route tables. The [wire option](docs/composer.md#http-headers) generates native helpers for common request and response headers. See the [warm route comparison with Go and Rust](benchmarks/laravel/README.md).

The experimental [persistent worker pool](benchmarks/laravel/pool.md) runs multiple standalone processes with bounded queues and independent TCP connections. The benchmark checks session continuity across mixed Laravel requests and compares fresh quote requests with stock PHP, Go and Rust. Append `,guards` to the HTTP options to [release unused session guards](docs/composer.md#session-guard-lifetime) when persistent workers reset authentication between requests. The optional [middleware factories](benchmarks/laravel/factories.md) reduce repeat construction costs during both dispatch and termination. The [injected middleware and route gathering options](benchmarks/laravel/injected.md) also specialize seven framework constructors and order authenticated middleware using live priorities. The [CORS and paced load study](benchmarks/laravel/cors.md) measures fresh service construction and separates worker time from client backlog at fixed request rates. The [independent load generator](benchmarks/laravel/admission.md) measures session-aware placement, rejected arrivals and responses completed within 2 ms under steady and burst traffic. Optional [dispatch deadlines and shared file sessions](benchmarks/laravel/deadlines.md) let queued requests expire before writing and allow authenticated clients to move between workers. The [shared-memory probe](benchmarks/laravel/memory.md) serializes concurrent Laravel session updates and compares adaptive and fixed dispatch deadlines. The [lock contention and framework profile](benchmarks/laravel/contention.md) covers 16 KiB sessions, worker fairness and Laravel request costs. The [dispatch study](benchmarks/laravel/dispatch.md) measures callable injection, URL matching and private directory checks. The [worker lifecycle checks](benchmarks/laravel/lifecycle.md) cover concurrent startup, replacing a worker and isolating authenticated sessions.

~~~sh
out=$(mktemp -d)
examples/frameworks/setup.sh "$out"
target/release/phpc discover "$out/laravel/request.php" > "$out/manifest.json"
target/release/phpc standalone --composer "$out/laravel/request.php" "$out/http"
export PHPC_STATE_DIR="$out/state"
export APP_KEY="$(php -n -r 'echo "base64:",base64_encode(random_bytes(32));')"
PHPC_TRACE=1 "$out/http" json
"$out/http" blade
~~~

The default `--composer` build keeps PHP sources and templates on disk. The experimental `--composer-vm` build replaces eligible vendor classes with compiled Zend modules. Use `PHPC_VM_TRACE=1` to see which modules load. See [what remains on disk](docs/composer.md#compiled-vendor-modules-on-macos) and [compact archive measurements](benchmarks/compact.md). Keep writable state and secrets outside the project. The [measurements](benchmarks/frameworks.md) separate startup, warm requests and dispatch.

## What gets compiled

PHP validates and tokenizes UTF-8 input without executing it. Rust recognizes consecutive functions immediately after `declare(strict_types=1);` and an optional first namespace declaration. Both bracketed and unbracketed namespaces work. After an unsupported declaration or statement, [independent function discovery](docs/function-discovery.md) can still compile later top-level arithmetic functions. It skips nested and conditional declarations and does not inline same-file calls through a gap. Use `PHPC_INSPECT_SKIPS=1 phpc inspect file.php` for skip reasons on stderr.

After that prefix and optional imports, the compiler also considers simple `final class` declarations without inheritance or interfaces. Eligible public instance methods return an integer and can use the scalar guards below. The compiler skips other members independently. Methods using dynamic calls, `$this`, arrays, magic names or side effects stay in PHP. `inspect` identifies each selected method by its qualified class and method name.

Eligible arithmetic functions take one to four parameters and return `int` on every path. In addition to `int` and an optional read-only `array`, the compiler can [infer integer paths](docs/linked-calls.md) for nullable, mixed and untyped parameters after explicit guards.

- Decimal integer literals, parentheses, unary minus, `+`, `-`, `*` and bitwise `&`, with PHP precedence.
- Initialized locals and assignments using `=`, `+=`, `-=` and `*=`. Parameters are read-only.
- Global `intdiv` and fully qualified `\intdiv`. Zero divisors, `PHP_INT_MIN` divided by `-1` and disabled builtins return control to Zend.
- Braced `if` statements with optional braced `else` and integer comparisons `<`, `<=`, `>`, `>=`, `===` or `!==`. Early returns work inside branches and loops. Every path that continues must initialize a local before it can be read.
- At most one loop at function scope. A counted loop looks like `for ($i = 0; $i < $n; ++$i)`. The counter must be new, start at 0 or 1, use `<` or `<=` against a parameter and increment by one with prefix or postfix `++`. The body may update accumulators and define temporaries. A temporary first assigned in the loop cannot be read after it because the loop might run zero times.
- Alternatively, `foreach ($items as $item)` iterates by value in PHP order. Use [integer values](docs/integer-reductions.md) directly, array fields such as `$item['quantity']` or plain `stdClass` properties such as `$item->quantity` throughout a loop. Names must be literal ASCII identifiers. A missing or non-integer field, a reference, a custom or lazy object, or an unexpected row type triggers replay in PHP. Only fields reached on the chosen path are checked.
- Positional calls to earlier eligible functions without loops in the same namespace. The compiler inlines their instructions, including checks on intermediate results and unused arguments. In a multi-file build, [guarded cross-file inlining](docs/linked-calls.md) follows eligible free functions through up to eight cross-file calls. The outer region checks the live PHP definitions of all linked callees.

The compiler [tracks integer ranges after inlining](docs/linked-calls.md#integer-range-analysis). It removes an overflow check only when the entire result range fits a signed 64-bit integer. Set `PHPC_ANALYSIS=1` during a build to see the inferred bounds, remaining checks and required function bindings. The [parcel example](examples/parcels/main.php) shows how a guard in a loop can prove arithmetic in other files safe.

A separate [JSON pattern](examples/checkout/README.md#native-dispatch) accepts one string and returns an integer. The compiler checks the complete decoder, validation loop and call to an earlier object reduction. It derives the field names, bounds and default from the source. `inspect` shows these and the zero-based consumer index under `schema` for `checked_json`.

A string-returning wrapper can encode that integer as a single JSON property followed by LF. The `checked_json_response` operation reports the decoder index and literal key under `response`. It returns a complete string to PHP before any output is written.

The reader matches escaped JSON keys and uses the last occurrence of each decoded name, just like PHP. Earlier values must still be valid JSON. If the final values fail validation, Zend runs the original PHP body to preserve error order and exception details. See the [checkout traces](examples/checkout/README.md#native-dispatch) and [duplicate key measurements](benchmarks/checkout/duplicates.md).

Array writes, by-reference iteration, superglobals, dynamic calls inside the function and other effects keep the function in Zend. The compiler limits each function to 512 instructions after inlining and limits expression nesting to 64 levels. The parser accepts up to 32 nested branches and checks the depth of inlined branch trees separately. Zend can still invoke a compiled function dynamically.

~~~sh
target/release/phpc inspect examples/loops.php
PHPC_TRACE=1 target/release/phpc run examples/loops.php 50000
~~~

The [order example](examples/loops.php) computes 28,625,000 cents with one native call. A second order deliberately overflows. The original loop runs again in PHP and reports the return type error from `lineTotal`. Only private integer state can be discarded this way. An overflow late in a loop can therefore cost nearly two passes. Long loops also poll for a pending VM interrupt every 1,024 iterations and return to Zend on detection. Exact signal timing and profiler events may differ.

The `inspect` command prints selected functions as JSON. It reports the trace label, qualified name, one-based declaration line and half-open byte range for replay. Simple binary functions show their actual operands. For `checked_region`, `checked_loop` and `checked_foreach`, operands are the parameters in declaration order and the range spans the body statements. An empty array means Zend handles everything.

The generated extension returns null on overflow or a failed runtime check. The PHP wrapper calls a fully qualified helper in a namespace derived from the build inputs. This example shortens the generated namespace for display.

~~~php
return \Phpc_abc123\phpc_native_0($a, $b) ?? $a + $b;
~~~

For larger bodies, the wrapper returns early on native success. A null result falls through to the original statements on their original source lines. Application code can still declare a global function named `phpc_native_0`. The extension and its actual functions remain visible to reflection. Zend handles binding, argument checks, dynamic calls, includes and return checks.

## Choose a launch mode

**Embed Zend and load modules from memory on macOS or Linux.** The [linked runtime](docs/embedded.md) runs PHP, OPcache and native code inside one executable without extracting a runtime or writing bytecode to disk. Build the pinned PHP 8.4.29 toolchain once and set `PHPC_EMBED_RUNTIME` as described in the guide.

~~~sh
target/release/phpc standalone --embedded --auto-extensions examples/demo.php target/demo-linked
target/release/phpc standalone --embedded --composer path/to/console.php target/console-linked
~~~

Use [automatic extension selection](docs/embedded.md#select-extensions-per-application) to link the extensions detected in application code and Composer metadata. Omit the flag for the full SDK profile. For ordinary CLI, directory bundles and the macOS launcher, use [explicit shared modules](docs/extensions.md). The [reviewed upstream suite](compatibility/upstream/README.md) adds 84 PHP 8.4.29 tests.

**Build a standalone macOS executable (experimental).** The single file includes PHP, OPcache, the linked non-system libraries, native extension and compiled Zend modules. Copy the executable by itself to a compatible host. First launch extracts the runtime to a private cache. See [standalone usage and limits](docs/standalone.md).

~~~sh
target/release/phpc standalone examples/demo.php target/my-demo
PHPC_TRACE=1 ./target/my-demo add
~~~

**Run from the source tree.** `phpc run script.php [args...]` preserves the supplied path, working directory and CLI arguments. A one-shot hook supplies the rewritten buffer on the original entry handle without inserting newlines. Ordinary includes use PHP's loader. Keep the entry stable while the compiler builds its snapshot. Zend-only scripts run directly. Scripts with embedded payloads using `__halt_compiler()` stay in Zend to preserve offsets.

**Reuse generated PHP.** Choose a new output directory.

~~~sh
target/release/phpc build examples/demo.php dist
php -n -d "extension=$PWD/dist/native.so" dist/main.php add
~~~

A Zend-only build emits just `main.php`. The demo can move with its extension after deleting the input. File constants, reflection and script-relative lookups now refer to the output location. Supply dependencies and assets in the expected layout.

**Run compiled modules (experimental).** The following commands need a matching PHP CLI and OPcache shared extension.

~~~sh
target/release/phpc pack examples/demo.php demo.vm
PHPC_TRACE=1 target/release/phpc exec demo.vm add
~~~

This creates a directory containing a manifest, native extension and compiled Zend modules. The original source can be removed. The runtime still requires phpc, PHP and OPcache. Use [`pack --files`](docs/bundles.md#move-an-application-with-its-resources) to include readable sources and selected assets for programs that depend on the filesystem. Use `pack --local` to keep the original paths. Only run trusted bundles. See [bundle usage and limits](docs/bundles.md) for explicit sibling modules, virtual paths, integrity checks and the [offline Composer example](examples/composer/README.md).

## PHP language compatibility

The [PHPT driver](compatibility/README.md) compares stock PHP with `phpc run` and explicit VM bundles. Run `python3 compatibility/phpt.py` after building the release CLI. Add `--local` for physical filenames or `--embedded` to also test the linked executable. It includes 31 original cases and accepts selected, trusted tests from an external PHP checkout. The tests measure PHP behavior independently of how much code runs natively.

## Performance and roadmap

The [inventory example](docs/linked-calls.md) compiles a loop and a helper in a second file into one native region. The [whole-loop measurements](benchmarks/loops.md) show where compiling a larger function pays off. The arithmetic loop entered C once per batch and nearly matched hand-inlined PHP with tracing JIT. The [earlier wrappers](benchmarks/dispatch/README.md) crossed the PHP boundary twice per iteration and were slower than stock PHP. Empty orders and fresh CLI launches still cost more in the measured builds. The [startup measurements](benchmarks/results.md#standalone-startup) separate first extraction from repeat launches. The [roadmap](docs/plan.md) tracks compatibility, runtime distribution and application packaging.

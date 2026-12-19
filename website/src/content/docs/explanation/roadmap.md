---
title: Roadmap
---

Keep a normal PHP development loop. At build time, compile functions whose behavior we can prove, and keep Zend responsible for everything else. The eventual deliverable is a per-platform executable containing native code, the matching runtime, compiled PHP modules and application resources.

## Current priorities

The following milestones guide new work. The numbered sections below record earlier work and experiments. Keep existing framework-specific optimizations available for regression tests. Prioritize improvements that apply to ordinary PHP.

1. **Source-free packaging.** The [first strict Composer build](../../guides/source-free/) runs Symfony Console with no PHP files in its cache. An explicit resource policy can add extensionless modules and omit named documentation and stubs. The [template adapter](https://github.com/nWidart/phpc/blob/main/examples/templates/README.md) now packages precompiled views as Zend modules. Virtual paths support SPL real paths and bounded globbing. Next, exercise another engine with its own class loader, cover generated dependencies and test virtual paths against more filesystem APIs. Verify each application after moving the executable and removing access to the build tree.
2. **Language compatibility.** The [PHPT driver](https://github.com/nWidart/phpc/blob/main/compatibility/README.md) compares stock PHP, the original-file runner, explicit VM bundles and the embedded executable on 31 original fixtures. Keep the [local physical path mode](../../guides/compiled-bundles/#keep-the-original-paths) separate from relocatable results. Original compile errors, replayed warnings and INI reads now have regression tests. The [pinned upstream selection](https://github.com/nWidart/phpc/blob/main/compatibility/upstream/README.md) adds 90 real PHP 8.4.29 tests. Extend it to more extension profiles, dynamic calls and failure recovery. Record unsupported and skipped tests separately. Publish denominators per runtime and mode.
3. **General native compilation.** [Independent function discovery](../function-discovery/) now resumes after unsupported declarations and executable statements. The compiler now lowers [integer array reductions](../integer-reductions/) with checked replay. The [linked inventory example](../linked-calls/) exercises branch exits, nullable and mixed type refinement and guarded cross-file calls. The [parcel example](../linked-calls/#integer-range-analysis) now combines transitive effect summaries and signed integer ranges across four files. Linking follows up to eight cross-file edges. [Same-class inlining](../function-discovery/#same-class-method-calls) now lets a loop incorporate a pricing method and its getter. The compiler leaves direct getters in Zend. See the [method comparison](../../benchmarks/reports/coverage-method-calls/) for where this pays off. The compiler can now bound several sums and differences in one loop. Next, measure live binding success and the cost of guarding larger call graphs, and track which missing facts prevent further native compilation. Measure time in native regions, Zend fallback and wrapper overhead separately before optimizing additional operations.
4. **Runtime distribution.** The [embedded macOS and Linux build](../../guides/embedded/) links the CLI SAPI, Zend, OPcache and native code and loads compiled modules directly from memory. It runs explicit and strict Composer applications. Automatic selection links a matching bytecode producer and application registry, with manual additions for dynamic dependencies. Next, measure peak memory, exercise Linux x86-64 and validate shared library deployment across distributions. Keep the extracting launcher as a reference.
5. **Application matrix.** Keep plain CLI, Composer, Symfony and Laravel cases. Add other frameworks, CMS projects, test runners, ORMs and template engines with the same compiler flags. Compare correctness before timing startup, memory and throughput.

## 1. Prove the boundary

Start with one CLI script. Use PHP's own parser to validate it. A Rust compiler recognizes a small grammar for pure functions in a strict file, emits a PHP extension in C, and builds it with the host compiler. PHP still owns the public function, including parameter names, coercion at call sites, and the declared return type. This lets indirect calls enter the same function as direct calls.

Check integer operations whenever the compiler cannot prove that the result fits. On overflow, resume the original expression in Zend so PHP decides whether the result becomes a float and whether the caller sees a TypeError. Only replay expressions or function bodies known to have no side effects. Leave unrecognized code in the VM. Never lower arbitrary source text into C.

The initial prototype compares stdout and exit status with the same PHP CLI configuration. Its tests cover operand order, overflow, dynamic dispatch, Zend-only scripts and reuse of compiled output. A separate trace confirms which calls ran natively.

## 2. Establish compatibility before widening the grammar

### Verified on macOS with PHP CLI 8.3.38 and 8.4.29 using `-n`

The original runner launched a temporary `main.php`. A native call succeeded, but file constants and reflection exposed the temporary path and a sibling require failed from a different working directory. PHP now opens the original entry. For native runs only, the extension intercepts `zend_compile_file` once for the primary script and supplies the rewritten scanner buffer. PHP keeps its own path resolution and included-file bookkeeping. Zend-only runs need no extension.

- Differential fixtures match stock PHP for file, directory and line constants, function reflection ranges, CLI paths and arguments, and an overflow TypeError's file, line and trace. Dispatch traces independently verify native execution and fallback.
- Hybrid and Zend-only runs preserve the caller's working directory, include search order, nested includes, `require_once __FILE__` and a nonzero exit status. An included file calls a native entry function.
- Scripts with `__halt_compiler()` stay in Zend to preserve payload offsets. Wrappers preserve line breaks but change byte positions.
- Reusable builds omit the hook. The demo runs twice after removing the input and moving the build directory. Its entry identity follows the moved `main.php`. This mode does not relocate dependencies or assets.
- A typed arithmetic representation records operand order, declaration location and the original expression for overflow. The inspect command exposes those decisions. Differential tests cover namespaces, returns with no space after the keyword, 64-bit limits, named arguments, dynamic names and collisions with global functions declared in includes.
- A Composer PSR-4 fixture exercises weak coercion from an autoloaded class, strict call errors, reflection and overflow traces. Tests use stock PHP as the reference and check native traces separately.

### Whole functions and counted loops

The [release comparison](../../benchmarks/reports/results/) showed that dispatching each tiny arithmetic operation to the extension costs more than stock PHP in the measured workload. Moving the trace flag lookup out of each call helped. The [direct helper control](../../benchmarks/reports/dispatch/) was faster on in-range inputs but omitted overflow fallback. The compiler now lowers [pure integer functions](../how-it-works/#what-gets-compiled) to numbered slots, checked operations, assignments and a counted loop. Earlier loop-free callees can be inlined. The PHP wrapper retains argument binding and enters C once for the whole calculation. Overflow or a pending interrupt discards native state and lets Zend execute the original body. An inclusive upper bound of `PHP_INT_MAX` goes directly to Zend to avoid overflowing the loop counter.

Differential tests cover zero trips, both bound operators, both increment forms, multiple accumulators, local temporaries, nested calls, named and weak arguments, ignored arguments that overflow and error lines during replay. Separate tests check code growth limits and reject uninitialized reads, references, parameter or counter mutation and visible effects. Compiled loops also run in relocated builds, VM bundles and standalone executables.

In the [order-size experiment](../../benchmarks/reports/loops/), plain PHP and JIT both won for empty orders. Whole-loop compilation reduced p50 and p95 for orders of two lines or more in every tested mode.

### Price validated JSON orders

The [checkout example](https://github.com/nWidart/phpc/blob/main/examples/checkout/README.md) exercises the split between ordinary application PHP and a native calculation. In the pricing-only configuration Zend decodes and validates each order, reports errors and writes the result. The compiler inlines conditional pricing into a read-only loop over the cart. It checks integer division before executing C division and tracks which locals are initialized along both paths through a branch. No user code runs while native results are speculative.

The compiler reads either array offsets or literal properties of plain `stdClass` rows, using Zend hash-table iteration and exact string lookups. The extension stores hashes of literal field names once per module. It makes no assumptions about field order, outer keys or array packing. Missing fields, references, non-integer values, custom handlers and lazy objects return control to PHP. Differential fixtures cover sparse arrays, skipped reads, user-defined offset access, property callbacks, warnings and exceptions after successful iterations.

### Stream independent orders

The [batch CLI](https://github.com/nWidart/phpc/blob/main/examples/checkout/README.md#batch-mode) reads one bounded record at a time and by default emits each response before accepting the next order. The single-document and streaming modes share validation and pricing. On the PHP decode path, decoded objects feed the native loop directly, eliminating a second array of line items. The tests include a live pipe with stdin still open, invalid records between valid ones, oversized records and recovery after removing the source of a compiled module.

The [end-to-end comparison](../../benchmarks/reports/checkout-batch/) includes process startup, input, decoding, validation, pricing, encoding, output capture and shutdown. It separates first extraction of each standalone from reuse of its runtime cache. A separate instrumented copy times the work inside the stream loop.

### Compile bounded JSON decoding and validation

The compiler now recognizes the [complete decoder and guards](https://github.com/nWidart/phpc/blob/main/examples/checkout/README.md#native-dispatch) and emits one helper for a valid order. It reads a restricted JSON object into a flat integer buffer, then runs the existing checked loop over the buffer. This avoids creating PHP objects or crossing the PHP boundary for each item. It does two passes over the data and uses up to 16,000 bytes of scratch storage per call on 64-bit PHP.

The [differential tests](https://github.com/nWidart/phpc/blob/main/tests/json.rs) compare output, exceptions, line numbers and JSON error state against PHP. They exercise an unrelated schema, disabled functions, overflow, the input cap, unusual key spellings and recovery between records. Unexpected shapes and malformed bytes cause a full replay. The original code determines which validation error wins. The [original measurements](../../benchmarks/reports/checkout-json/) separate this change from pricing alone and from PHP's tracing JIT. For 50,000 matching orders the reusable build took 240 ms at p50 versus 416 ms with native pricing alone. That version replayed any order with unused properties.

### Read streams and validate extra properties

The CLI now requests 64 KiB reads while retaining a per-line byte cap and immediate responses. The [stdin comparisons](../../benchmarks/reports/checkout-input/) isolate file input, small writes and large pipe writes. Much of the original time in `fgets` depended on the writer. Tests exercise a response before EOF, CRLF and UTF-8 spanning reads and recovery after an oversized record.

The native reader skips unused order and item properties after checking the syntax of every value, including UTF-8, surrogate pairs, number grammar and container depth. Unknown keys can repeat. On 50,000 orders with an extra field, median time through the large-write pipe fell from 481 ms to 133 ms. That version still replayed escaped names.

### Encode JSON responses and group writes

The [response optimization](https://github.com/nWidart/phpc/blob/main/examples/checkout/README.md#native-dispatch) shares a checked decoder and pricing loop with the integer-returning function. A successful call allocates the result string directly, including the LF. PHP retains control of output so replay cannot duplicate a write. The compiler currently admits one integer field with a literal identifier as the key. Tests cover signed extremes, disabled or replaced encoders, overflow, exception locations and JSON error state.

The [output comparison](../../benchmarks/reports/checkout-output/) separates PHP encoding from writing and compares a native decoder with a native response. Buffered mode is opt-in. Tests verify a complete block before EOF, partial blocks at EOF, exact line order across validation failures, positive short writes, zero progress and broken pipes.

### Match escaped keys and avoid repeated native parsing

The reader checks literal keys first. On a miss it validates the string and compares decoded characters with the two possible schema names without allocating a new string. An escaped spelling selects the same field as its literal spelling. PHP handles invalid property names and malformed records so the original error order is preserved.

The compiler records which verified response functions call each decoder. If the response helper already attempted the computation, its PHP call to the decoder can go straight to the original body. The helper checks the active PHP frames and encoder availability. It retains no failed input or state across calls. [Differential tests](https://github.com/nWidart/phpc/blob/main/tests/response.rs) check multiple wrappers sharing a decoder, a same-named method, direct calls, replacement encoders and exception frames. The [matched benchmark](../../benchmarks/reports/checkout-fallback/) separates eliminating a miss on escaped names from reducing work on a real miss.

### Resolve duplicate fields before pricing

The [native reader](https://github.com/nWidart/phpc/blob/main/src/json.c) now keeps the last value of each decoded key. It checks JSON syntax even for discarded values but defers schema decisions until the containing object is complete. A replacement list reuses the bounded row buffer. Only the final list reaches checked arithmetic. If a row is invalid and no opening array bracket remains, the reader returns to PHP immediately because a valid replacement list is impossible.

[Differential tests](https://github.com/nWidart/phpc/blob/main/tests/json.rs) cover escaped aliases, overwritten type and range failures, oversized lists, malformed discarded values, error precedence and arithmetic overflow. The [paired benchmark](../../benchmarks/reports/checkout-duplicates/) separates valid duplicates from early and late validation errors that still run in Zend.

Next, profile allocations and validation on genuine errors. Consider extending the response grammar to multiple scalar fields while keeping writes outside speculative computation.

## 3. Persist the VM portion

The [disk-cache probe](https://github.com/nWidart/phpc/blob/main/experiments/vm-cache/README.md) established that stock PHP can reuse cached code but still opens a physical entry. Moving the script changes the cache key. Copying a cache file under a new key also leaves old paths in the compiled code.

The experimental [pack and exec commands](../../guides/compiled-bundles/) compile explicit modules under a stable virtual root. Tests remove the inputs, move the bundle, and compare output, CLI arguments, nested paths, include-once behavior, native calls, fallback and exit status. Missing or damaged files and mismatched runtime metadata fail before the application runs. An actual PHP 8.4 bundle was also rejected under 8.3. Each build requires its own compatible runtime.

Next, test larger dependency graphs and generated PHP. Evaluate alternatives to copying every module at startup. Resolve lifecycle and integrity requirements for distributing a runtime before treating the cache layout as a release format.

## 4. Package a real application

The [Composer CLI](https://github.com/nWidart/phpc/blob/main/examples/composer/README.md) runs from compiled modules after removal of its sources and generated autoloader files. It uses an authoritative class map. Tests compare output and full exception traces with the virtual root substituted for the source directory.

The [standalone macOS CLI](../../guides/standalone/) embeds the relocated PHP runtime, linked libraries, OPcache, extension and compiled modules in one executable. The demo and Composer example ran locally with an empty PATH and Homebrew access denied. [Measurements](../../benchmarks/reports/results/#standalone-startup) show that reusing verified native code improves repeat startup. First launch still extracts a full PHP distribution.

Next, test on a separate clean Mac without PHP or Composer, reduce runtime size and first-launch cost, and address distribution signing and third-party notices. Keep secrets and writable state outside the bundle.

### Symfony and Laravel acceptance criteria and evidence

- Discover the full required dependency tree automatically from the application entry and Composer metadata. Package application code, transitive packages, generated Composer autoload files and required bootstrap files without a hand-written list of PHP modules.
- Identify unresolved dependencies and report where discovery stopped. Include a test with an unresolved reference so a partial package cannot silently pass.
- Capture stock PHP output, diagnostics and exit status for each framework fixture. Move the standalone executable, make the original project and vendor tree unavailable, and verify the same behavior from an unrelated working directory.

The [Composer mode](../../guides/composer-builds/) meets these checks for the [framework fixtures](https://github.com/nWidart/phpc/blob/main/examples/frameworks/README.md). Symfony Console resolves an injected service through its container. A fresh Laravel 13 application lists Artisan commands. The HTTP fixture handles a request through middleware, a controller and an injected service, then returns JSON or renders a Blade view. Discovery found 12 installed Symfony project packages and 77 Laravel project packages. The [project tests](https://github.com/nWidart/phpc/blob/main/tests/project.rs) cover missing dependencies, unresolved includes, stale maps, relocation, native dispatch across files and modified caches.

The default Composer standalone keeps physical sources. The opt-in [Composer VM build](../../guides/composer-builds/#compiled-vendor-modules-on-macos) compiled 369 vendor files for Symfony and 4,818 for Laravel. It retains Composer bootstrap files, path-sensitive sources, application code, config and Blade templates. Bytecode loads on demand under virtual paths. Filesystem checks on removed sources and resource paths derived from reflection still need compatibility work. Composer discovery covers installed packages and conventional paths. Dynamic application dependencies still require diagnostics and relocation tests.

### Choose the next optimization from measurements

The [framework measurements](../../benchmarks/reports/frameworks/) show that the small arithmetic methods in the controller and service are slower in isolation and contribute little to the total HTTP cost. Keep dynamic dispatch in Zend and compile the parts whose inputs can be checked cheaply. The [startup comparison](../../benchmarks/reports/startup/) measures four-worker verification and a separate verified cache of requested modules. The [compact archive comparison](../../benchmarks/reports/compact/) covers per-module compression, full block verification and overlapping cache checks. Next, measure cold extraction separately from signature checks on a clean Mac and evaluate a smaller PHP distribution. Keep module verification and physical resource compatibility in those comparisons. For throughput, measure larger application calculations and a realistic request mix before deciding which methods to lower.

The [warm Laravel comparison](../../benchmarks/reports/laravel/) now covers guarded DI and the opt-in HTTP mode. The latter resolves eligible middleware lists in native code at dispatch and termination. Both phases still construct middleware through the live container. The fixture clears session attributes between requests after observing CSRF token reuse across distinct session IDs. A fixed GET over loopback verifies two alternating clients with encrypted cookies. The [controller and session experiments](../../benchmarks/reports/laravel-specializations/) profile startup, URL tracking, persistence and both cookie paths. The optional action plan substantially reduces argument discovery time in isolation. Session cookie expiry and empty flash data account for most of the full-route gain. The [cookie and URL experiments](../../benchmarks/reports/laravel-cookies/) add native JSON processing around encrypted payloads and direct history writes. A packaged VM worker now exercises returning clients on the same socket protocol. The [transient service comparison](../../benchmarks/reports/laravel-transients/) covers a native check for applicable callbacks and live resolution of the final constructor dependency. Both phases still construct fresh middleware where required.

The opt-in [lazy middleware pipeline](../../benchmarks/reports/laravel-pipeline/) cuts closure creation on short circuits and reduces isolated full-chain dispatch cost. The single-route VM worker showed no consistent throughput improvement over TCP.

The [mixed route comparison](../../benchmarks/reports/laravel-routes/) covers early and late matches, explicit binding, enum failure and recovery, missing routes and method errors. The opt-in routes specialization filters URI misses and streamlines method lookups. It helps most on long scans. Parameter binding and exception reporting and rendering remain in Laravel.

The [transport benchmark](../../benchmarks/reports/laravel-transport/) uses four returning clients with explicit binding, an enum, cookie round trips and a 90% success mix. The optional wire helpers accelerate server header extraction, normalization and response header formatting. A rolling pair of in-flight requests reduced idle time for the single worker at a cost in individual latency.

The [persistent worker pool](../../benchmarks/reports/laravel-pool/) measures 1–16 independent processes with bounded admission, response deadlines and per-worker connections. Eight workers with a two-request window and no extra queue sustained about 29k mixed requests/s locally. More workers increased tail latency. Fresh-client Go and Rust comparisons now share the transport. Their middleware and session work still differ.

The [worker lifecycle experiments](../../benchmarks/reports/laravel-lifecycle/) cover coordinated extraction, draining and replacing one process while peers continue, and authenticated web requests from separate client processes. The fixture resets session, guard, facade and scoped state between requests.

[Authenticated request profiles](../../benchmarks/reports/laravel-guards/) found that session guard refresh callbacks accumulated across resets. The optional `guards` specialization allows discarded guards to be collected and prunes their registrations on rebinding. Remaining memory growth in the fixture tracks stored array sessions.

[Middleware resolution profiles](../../benchmarks/reports/laravel-factories/) showed that middleware resolution accounts for about half of termination time on this fixture. The opt-in `factories` path creates fresh constructorless middleware after checking the live container. It reduced resolution costs during both dispatch and termination.

[Injected middleware and route gathering](../../benchmarks/reports/laravel-injected/) now cover seven audited constructors, live interface and parent priorities, and controllers with no exclusion attributes. The authenticated worker profiles show consistent reductions in middleware time. Eight-worker tail latency was mixed.

[CORS construction and paced load](../../benchmarks/reports/laravel-cors/) now cover the default fresh middleware and service pair, with fallback on live overrides. Controlled arrival schedules showed that waiting behind a previous request on the same connection can dominate high-percentile latency. Increasing client and worker counts together improved scheduled p99 in most pairs while worker p99 was mixed.

[Independent load generation and session-aware admission](../../benchmarks/reports/laravel-admission/) now account for every scheduled arrival, worker queue delay, rejected work, useful throughput and worker CPU time. Session handles pin to a worker generation by default and fail closed on ambiguous outcomes.

[Dispatch deadlines and shared session storage](../../benchmarks/reports/laravel-deadlines/) let queued requests expire before sending and opt individual sessions into least-loaded placement. Sequential Laravel file sessions survived clean worker replacement across stock and standalone processes.

[Shared-memory sessions and adaptive dispatch](../../benchmarks/reports/laravel-memory/) add a bounded, volatile Laravel fixture with process-shared locks and a reusable service-time estimator. Four workers exercised concurrent updates, stale cookies and logout contention. The [contention and framework study](../../benchmarks/reports/laravel-contention/) separates request and storage locks, tests serialized records through 16 KiB and profiles authenticated middleware, session operations, container calls and termination. Next, measure sustained contention with skewed session sizes, varying service times and constrained descriptor limits. The [dispatch study](../../benchmarks/reports/laravel-dispatch/) verified single-pattern matching, callable injection and combined access checks. Directory validation still costs about 20 µs. Investigate response preparation while preserving middleware changes, events and custom responses. Compare durable backends, crash recovery and cleanup before production use. Investigate slow PHP child starts, request-scoped controller dependencies and application singletons before generalizing the worker. Preserve authentication, cookie validation and token checks.

The [Laravel revision checks](../../benchmarks/reports/laravel-revisions/) cover the tagged 13.48.0 release and three benchmark revisions alongside 13.46.0. They require live session and application traces as well as output parity. The two optimized trees keep their own controller exclusion check. Native routing and lazy continuations remain available.

A deferred Blade experiment could measure a guarded integer path through the default encoder on nested views and on a full web request. Preserve custom encoders, late static binding and all non-integer behavior. Compare against the optimized framework and retain a change only with a measured end-to-end benefit. Keep duplicate detection, wildcard validation and eager loading in the framework while evaluating that work.

## Decisions to revisit

The initial C backend makes Zend interop observable with the local toolchain. Evaluate Cranelift or LLVM once the IR and workload justify it. A native call for one addition may cost more than the addition itself. Optimize larger regions only with evidence. Portable bytecode, full PHP compatibility and speedups are open research questions.

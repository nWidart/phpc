---
title: Branches, type inference and linked functions
---

:::note
Commands on this page run from a clone of the repository and call `target/release/phpc`. If you installed phpc, call `phpc` instead.
:::

The [inventory example](https://github.com/nWidart/phpc/blob/main/examples/inventory/main.php) calculates how many units to order. A [second module](https://github.com/nWidart/phpc/blob/main/examples/inventory/stock.php) subtracts reservations from each bin's stock and returns zero for an oversold bin. The caller rejects a non-integer target, handles a missing limit and stops reading as soon as the order reaches the limit.

~~~sh
cargo build --release --locked
php -n examples/inventory/main.php
target/release/phpc pack examples/inventory/main.php target/inventory.vm stock.php
PHPC_TRACE=1 target/release/phpc exec target/inventory.vm
~~~

For a single executable, first [prepare the embedded toolchain](../../guides/toolchain/).

~~~sh
target/release/phpc standalone --embedded --auto-extensions \
  examples/inventory/main.php target/inventory stock.php
PHPC_VM_TRACE=1 PHPC_TRACE=1 target/inventory
~~~

Both builds print `14`, `5`, `-1` and `0` on separate lines, matching stock PHP. Each invocation of `replenishment` produces one `phpc_native_0 native` line. The inner helper has no separate dispatch. The embedded VM also reports loading both files. These traces establish which code ran. They do not measure throughput.

## What the compiler proves

- The parser tracks whether a braced statement can reach the next statement. When both sides continue, each local must exist on both edges. If one side returns, only the other side contributes definitions. A loop might never run, so a new definition or type fact inside it cannot establish a fact on exit.
- A strict `?int` or `int|null` parameter can be used as an integer on the non-null path of `$x === null` or `$x !== null`. Use `\null` after imports. PHP permits a constant import named `null`.
- A `mixed` or untyped parameter requires an `is_int($x)` or `!is_int($x)` test before use as an integer. Spell the builtin `\is_int` in namespaces or after imports. A numeric string takes the non-integer branch. A disabled or user-replaced builtin triggers replay. Arguments stay immutable. Arbitrary union types, implicit coercions and inferred return signatures remain outside this pass.
- Each early return assigns a result and jumps to the end of its own region. Inlining remaps that result and exit to fresh slots, so returning from a helper resumes its caller. Checked overflow and guard failures return control to the original PHP body. Unreachable expressions and later array rows are skipped.

## How linking works

Relocatable `pack`, explicit `standalone --embedded` and Composer builds analyze the supplied modules together. Composer native analysis covers eligible application files and [explicitly selected packages](../../guides/composer/#native-dependency-selection). Blade sources remain excluded. A single-file `inspect` cannot predict which extra calls will link. The original-file runner and `pack --local` retain entry-only native compilation.

The linker starts with independently compilable functions. Each round can use loop-free scalar functions from previous rounds. This lets a caller use a helper whose own dependencies live in other files, regardless of module order. A chain can cross up to eight file boundaries. Same-file calls can add more steps within the existing 512-instruction and nesting limits. Beyond those limits Zend can still invoke a compiled inner function.

The extension precomputes the hash of each linked function name at module startup. It checks the current Zend function and wrapper on every call.

Only fully lowered integer bodies have an effect summary. A transitive summary collects every required external function, records builtin dependencies and distinguishes scalar helpers from loops and array readers. The latter can be native callers but cannot be inlined. Recursive cycles, unknown functions, writes with observable effects and dynamic calls prevent compilation of the enclosing body. A guarded mixed or nullable helper can accept an already proven integer. Its type test then has a known result, but the outer region still checks that `is_int` is internal. A disabled or user-replaced `intdiv` triggers replay when execution reaches the division.

Use fully qualified names such as `\Inventory\available`. Bare names can link only in the initial global function prefix before imports and executable statements. Method bodies may call fully qualified free functions. A [cross-class loop](../function-discovery/#cross-class-static-calls) can also call a fully qualified public static helper. Zend still handles entry dispatch.

Packaging a file does not register its functions. Before the native region runs, the extension looks up each linked name in the live Zend function table. It expects a PHP function whose first opcode after parameter reception calls the exact generated helper for that build and target. Missing definitions, ambiguous names or unfamiliar opcode layouts cause replay. This checks the generated wrapper convention in trusted applications. Do not mix generated wrappers and extensions from different builds or modify staged code. This check is not an authenticity mechanism.

For static helpers the guard reads the live class and method tables without requesting autoload. It requires a linked user class with the expected name and a public static method with the expected declaring scope, name and generated wrapper. An alias, inherited implementation, magic dispatch or replacement must run through PHP. An ambiguous export cannot authorize a native call. The guard checks transitive dependencies too, including small functions that the default [scalar entry rule](../function-discovery/#scalar-entry-costs) keeps in Zend for direct calls.

## Integer range analysis

The [parcel example](https://github.com/nWidart/phpc/blob/main/examples/parcels/main.php) accepts weights from 1 through 30,000 grams. For each valid item it calls `price`, which calls `blocks`, which calls `roundUp`. The latter adds 499 before division into 500-gram blocks. That addition could overflow for a direct caller. Inside the outer loop, the result must be between 500 and 30,499.

~~~sh
out=$(mktemp -d)
php -n examples/parcels/main.php
PHPC_ANALYSIS=1 target/release/phpc pack examples/parcels/main.php "$out/parcels.vm" \
  price.php blocks.php round.php
PHPC_TRACE=1 target/release/phpc exec "$out/parcels.vm"
~~~

The two runs print `40500`, `0` and `-1` on separate lines. The bundle emits one `phpc_native_0 native` trace for each batch, including the empty and rejected batches. With the embedded SDK configured, the same example can run as one executable.

~~~sh
target/release/phpc standalone --embedded --auto-extensions \
  examples/parcels/main.php "$out/parcels" price.php blocks.php round.php
PHPC_VM_TRACE=1 PHPC_TRACE=1 "$out/parcels"
~~~

At build time `PHPC_ANALYSIS=1` adds a JSON line on stderr for each emitted integer computation. The report names the `function` and numeric `kernel`. The `effects` object records lowercase bindings, cross-file depth, builtin requirements and loop or row use. The `proven` map gives inclusive result intervals by temporary slot. The `checked` count covers remaining addition, subtraction and multiplication overflow checks. It excludes type, binding, interrupt and division guards. For `shippingTotal`, depth is three and no arithmetic overflow checks remain. The three independently callable helpers still have checks. Runtime dispatch requires a separate trace.

- Analysis runs on the expanded instructions. Comparisons restrict both branches, surviving paths merge by taking the smallest enclosing interval, and returns rejoin at the matching inlined call. Calculations use wider intermediates. After a checked operation, only successful 64-bit results reach subsequent instructions.
- A counted loop or `foreach` can carry several sums and differences. The compiler counts writes on both sides of every branch. An accumulator qualifies when its only write is a top-level addition or subtraction, even if other statements follow it.
- A preliminary pass starts with unknown values for every modified local. It bounds each update where it occurs and captures limits imposed by operations such as a mask. The compiler discards preliminary proofs and return paths. The final pass includes the initial values, at most one fewer prior update than the trip limit, and the zero-trip path at loop exit. It retains overflow checks for any operation whose result could leave the integer range.
- Validated JSON gives the fused calculation field, option and row-count bounds. The ordinary PHP array entry gets its own analysis without those assumptions. In the [checkout example](https://github.com/nWidart/phpc/blob/main/examples/checkout/checkout.php) the decoder proves all seven additions, subtractions and multiplications safe. The array entry retains six overflow checks. The JSON response encoder shares the decoder computation.
- Generated code that uses a proof first checks for 64-bit `zend_long`. An unproven operation retains its overflow check. Failure replays the original PHP body so Zend decides how to handle overflow, exceptions and type errors.

## Verification

The [flow tests](https://github.com/nWidart/phpc/blob/main/tests/flow.rs) compare outputs, errors and dispatch traces. The [linking tests](https://github.com/nWidart/phpc/blob/main/tests/linked_calls.rs) cover deferred includes, alternate definitions, duplicate names, recursion, imported aliases, method callers and source removal. The [deep-call tests](https://github.com/nWidart/phpc/blob/main/tests/deep_calls.rs) cover five-file loops, shared callees, missing or replaced functions, side effects and exception frames. The [accumulator tests](https://github.com/nWidart/phpc/blob/main/tests/accumulators.rs) cover multiple updates, masked values, conditional writes, early returns and overflow on the last iteration. The [range tests](https://github.com/nWidart/phpc/blob/main/tests/ranges.rs) check generated C, late overflow, schema bounds, builtin replacement, depth limits and relocated execution. To include embedded execution, export `PHPC_EMBED_RUNTIME` before running `cargo test --test flow --test linked_calls --test deep_calls --test ranges --test accumulators`.

### Native execution after relocation

Run the [dispatch tests](https://github.com/nWidart/phpc/blob/main/tests/native_evidence.rs) to check which calls reached native code. Set `PHPC_EMBED_RUNTIME` to an [embedded SDK](../../guides/executable/) to include both executable builds.

~~~sh
cargo test --locked --test native_evidence -- --show-output
~~~

The tests build a [two-file application](https://github.com/nWidart/phpc/blob/main/tests/fixtures/native/main.php), move the artifact, and remove the source directory and any training profile. Packed runs use stock `php -n` from PATH as the reference. Embedded runs use the SDK's own CLI. Without the SDK, look for the two explicit `SKIP` lines in the output. Cargo counts those early returns as successful tests.

Each case runs twice. The first run compares exit status and both output streams with PHP, including exception messages, source basenames, lines and call frames. The second also requires the exact sequence of native helper IDs and outcomes. The reported counts measure helper calls. An inlined call has no separate event, and replay can enter another helper.

- `property` reads a changed property, dispatches an override, then recovers after an unset property and overflow.
- `linked` exercises the missing function guard, loads [the dependency](https://github.com/nWidart/phpc/blob/main/tests/fixtures/native/pricing.php), then overflows inside the callee. The linked target must survive even when training never loaded it.
- `cold` calls a tiny function and an unobserved one. The cost rule drops the tiny wrapper. Adding the training profile drops the other wrapper too. That case must then produce zero helper events while preserving the PHP error and exit status 23.

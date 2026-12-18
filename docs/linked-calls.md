# Branches, type inference and linked functions

The [inventory example](../examples/inventory/main.php) calculates how many units to order. A [second module](../examples/inventory/stock.php) subtracts reservations from each bin's stock and returns zero for an oversold bin. The caller rejects a non-integer target, handles a missing limit and stops reading as soon as the order reaches the limit.

~~~sh
cargo build --release --locked
php -n examples/inventory/main.php
target/release/phpc pack examples/inventory/main.php target/inventory.vm stock.php
PHPC_TRACE=1 target/release/phpc exec target/inventory.vm
~~~

For a single executable, first [prepare the embedded toolchain](embedded.md).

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

Relocatable `pack`, explicit `standalone --embedded` and Composer builds analyze the supplied modules together. Composer native analysis covers eligible application files, excluding vendor code and Blade sources. A single-file `inspect` cannot predict which extra calls will link. The original-file runner and `pack --local` retain entry-only native compilation.

The first pass identifies loop-free integer functions that compile independently. The second pass substitutes their checked instructions at eligible positional calls. The table is frozen before that pass, so a cross-file chain cannot recursively expand. Same-file inlining can still surround a linked call. The existing instruction and nesting limits apply. Use fully qualified names such as `\Inventory\available`. Bare names can link only in the initial global function prefix before imports and executable statements. Method bodies may call fully qualified free functions. Method dispatch itself stays in Zend.

Packaging a file does not register its functions. Before the native region runs, the extension looks up each linked name in the live Zend function table. It expects a PHP function whose first opcode after parameter reception calls the exact generated helper for that build and target. Missing definitions, ambiguous names or unfamiliar opcode layouts cause replay. This checks the generated wrapper convention in trusted applications. Do not mix generated wrappers and extensions from different builds or modify staged code. This check is not an authenticity mechanism.

The [flow tests](../tests/flow.rs) compare outputs, errors and dispatch traces. The [linking tests](../tests/linked_calls.rs) cover deferred includes, alternate definitions, duplicate names, recursion, imported aliases, method callers and source removal. To include embedded execution, export `PHPC_EMBED_RUNTIME` before running `cargo test --test flow --test linked_calls`.

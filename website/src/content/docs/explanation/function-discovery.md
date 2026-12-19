---
title: Finding independent PHP functions
---

:::note
Commands on this page run from a clone of the repository and call `target/release/phpc`. If you installed phpc, call `phpc` instead.
:::

In a file starting with `<?php declare(strict_types=1);`, an unsupported function or an executable statement no longer hides all following arithmetic functions. The compiler asks the target PHP to parse the file without executing it. Zend still owns function registration, invocation, argument checks and error reporting.

~~~php
<?php declare(strict_types=1);
function label(int $x): string { return "$x cents"; }
echo label(total(125, 3)), PHP_EOL;
return;
function total(int $unit, int $count): int { return $unit * $count; }
~~~

PHP registers the top-level `total` before executing the call, even with the intervening `return`. The compiler can replace its multiplication with a checked native call. The original expression remains available for overflow. The string-producing `label` and the call site run in PHP.

## Scope and name resolution

- The initial consecutive functions retain their existing same-namespace inlining and JSON rules.
- After that prefix, discovery checks each named function independently, in source order. It retains the existing arithmetic, branch, loop and array guards. A later function cannot inline or be inlined by a caller in the same file. [Linked applications](../linked-calls/) can resolve explicitly qualified calls across files. A PHP caller can still dispatch to its compiled callee.
- Imports can change the meaning of even `intdiv`. After the prefix, spell that function with a leading backslash. String builtins follow the rules below. Forward references between free functions and later JSON patterns stay in Zend.
- For named declarations the scanner requires a declaration boundary and tracks both braces and PHP's alternative control syntax, including `if ... endif` and `switch ... endswitch`. It skips nested named functions, traits, anonymous classes, conditional declarations and attributed declarations. Token kinds distinguish literal string content from interpolation braces.
- Discovery stays inside the first namespace and the initial PHP block. A subsequent `declare` ends discovery even inside a method. On PHP 8.3 and 8.4 a tick directive there can cause observable callbacks during later functions. Files with `__halt_compiler()` stay entirely in Zend.

## String lengths and byte scans

~~~php
<?php declare(strict_types=1);
function checksum(string $s): int {
    $sum = 0;
    for ($i = 0; $i < strlen($s); ++$i) {
        $sum += ord($s[$i]);
    }
    return $sum;
}
var_dump(checksum("A\0\xff")); // int(320)
~~~

Save the example as `scan.php` and run `PHPC_TRACE=1 target/release/phpc run scan.php`.
The entire loop emits one `phpc_native_0 native` line. PHP strings are byte sequences.
The length includes embedded NULs and each read yields an unsigned integer from 0 to 255.
A multibyte character takes several positions.

- Named functions and methods can pass a `string` parameter unchanged to a matching inlined helper. They can use the string as an array key or read its length and bytes with `strlen($s)` and `ord($s[$i])`. The offset may be an integer expression. String writes, substrings and implicit operand conversions stay in PHP.
- A counted loop can test the length directly or use a local integer bound that the loop never writes. Direct length tests read the immutable parameter once. A read from a different string always checks that string's own bounds.
- In a namespace, use `\strlen` and `\ord`. After the initial global function prefix, any function import in the scanned region disables bare names, including grouped imports. Ordinary class imports are fine.
- The extension checks that every required builtin is internal, including dependencies of inlined functions. A disabled or replaced builtin, a negative or out-of-range offset, or an arithmetic overflow returns control to the original PHP body. PHP then handles relative offsets, warnings and exceptions at their original locations. Untaken branches never read an offset.

## Array key reads

~~~php
<?php declare(strict_types=1);
function outstanding(array $counts, string $key): int {
    return $counts['total'] - ($counts[$key] ?? 0);
}
$counts = ['total' => 12, 1 => 5, '01' => 3];
var_dump(outstanding($counts, '1'));    // int(7)
var_dump(outstanding($counts, '01'));   // int(9)
var_dump(outstanding($counts, 'paid')); // int(12)
~~~

Named functions and methods can read integers from one read-only `array` parameter.
Use an integer expression, a `string` parameter or a quoted literal without escapes
or NUL bytes. Zend applies PHP's numeric key rules, so `'1'` selects integer key
`1` and `'01'` stays a string. A runtime string key can contain any bytes.

A plain read of a missing key, a reference or a non-integer value returns control
to the original PHP body. PHP then issues any warnings at the original line.
A decimal integer default such as `?? -1` handles missing keys and null values
natively. Parenthesize the whole coalescing expression when using it in arithmetic.
Only the chosen branch reads its keys. Both index and value arithmetic retain
overflow checks unless the compiler proves the operation safe.

Writes, multiple array parameters, keys requiring coercion and computed defaults
stay in Zend. Array readers keep their PHP call boundary. `PHPC_ANALYSIS=1`
reports `reads_keys` for direct reads and `reads_rows` for `foreach`.

## Integer closures and arrow functions

~~~php
<?php declare(strict_types=1);
$rate = 3;
$price = function (int $units) use ($rate): int { return $units * $rate; };
$adjust = static fn(int $amount): int => $amount + $rate;
$rate = 10;
var_dump($adjust($price(units: 4))); // int(15)
~~~

Zend creates both closures and captures the value 3. It handles invocation, named arguments, binding and reflection. Only the body can enter native code, even when the closure occurs inside another function or method. The compiler never exports a closure as a named call target. In `inspect`, `{closure}@line:offset` uses the one-based line and zero-based byte offset of `function` or `fn` to distinguish bodies on the same line.

- Each parameter and the return type must be `int`. The compiler accepts up to four required parameters and up to eight inputs in total, including read-only captures. A closure with no parameters needs at least one capture.
- Explicit `use ($rate)` and implicit arrow captures pass through a runtime integer check without coercion. A non-integer capture, failed guard or arithmetic overflow returns control to the original PHP body. An undefined explicit capture still warns at creation. A missing implicit capture warns at its original read.
- Reference captures, reference parameters or returns, capture writes, `$this` access, effects and unsupported expressions stay in Zend. The compiler must recognize the entire arrow expression. The optional [cost rule](#scalar-entry-costs) also applies to small closures.

## Methods of named classes

An ordinary class can follow imports or statements. Zend resolves the call, checks visibility and binds the receiver. The compiler considers each method separately. Eligible methods can be static or instance methods, public, protected or private. Methods that return integers follow the rules above. Methods that [build arrays](../integer-reductions/#sequential-loops-and-property-tables) can also use by-value `foreach`. Magic methods, calls through `static::` and methods with observable effects stay in PHP. `inspect` identifies each selected method by its qualified class and method name.

## Typed property reads

~~~php
<?php declare(strict_types=1);
class Pricing {
    public function __construct(private int $rate, private int $fee) {}

    public function total(int $count): int {
        $sum = 0;
        for ($i = 0; $i < $count; ++$i) {
            $sum += ($i & 15) * $this->rate + $this->fee;
        }
        return $sum;
    }
}
~~~

An eligible instance method can read a directly declared `int` property, including a promoted or readonly property. A method with no arguments needs at least one such read. The scanner recognizes a literal property name, an explicit integer type and visibility. Use one declaration per property. Access through another receiver, static or computed names, nullable types, assignments and general object operations remain in PHP.

For integer results, the native helper takes the receiver from the calling Zend frame. It verifies the exact declaring class and ordinary object handlers. Every distinct read site checks live property metadata, rejects hooks, and requires an initialized integer slot. A subclass executing its parent's implementation, a lazy receiver, a proxy, an unset property, a reference or arithmetic overflow returns control to the original PHP body. No speculative property handler runs. An override can have its own compiled implementation. An array builder reading a declared array property can also accept a child with a compatible slot layout, provided the builder inlines no instance methods.

Each read site retains the checked integer for the remainder of that invocation. A skipped branch or a loop with zero trips never reads its property. The compiler allows no object writes or observable calls in the region. All retained values die on return or replay. Methods with property reads cannot be inlined into free functions. `PHPC_ANALYSIS=1` reports `reads_properties` for these methods.

## Same-class method calls

Within a strict instance method, phpc can expand a literal call such as `$this->line($quantity)`. A loop can then run in one native call, even when the line method calls a getter defined later in the class. See the [complete pricing class](https://github.com/nWidart/phpc/blob/main/benchmarks/coverage/method_calls.php).

~~~sh
cargo build --release --locked
PHPC_INSPECT_SKIPS=1 target/release/phpc inspect benchmarks/coverage/method_calls.php
PHPC_ANALYSIS=1 PHPC_TRACE=1 target/release/phpc run benchmarks/coverage/method_calls.php 1
~~~

`rate` and `line` have no native entry points. `pair` expands four calls and `total` expands two, counting nested calls once per source site. The latter runs one native helper per invocation regardless of the trip count. The analysis field `effects.inlined_methods` counts these expansions. Runtime traces count native entries and fallback.

The profitability rule is deliberately narrow. A single property fetch or a method with exactly one expanded call and no loop stays in Zend when called directly. Other methods can still use their summaries. Loops and bodies with several expanded calls can share the cost of checking the receiver. Empty loops can still lose to PHP. See the [matched experiment](../../benchmarks/reports/coverage-method-calls/).

- Only instance methods declared in that same class can supply a summary. They accept positional integer and string arguments and return an integer. A getter may take no arguments. The compiler rejects callee loops, recursion, dynamic names, by-reference arguments and observable effects.
- Four rounds resolve forward calls. A caller may expand at most 32 method calls within the existing instruction budget. An unresolved dependency leaves the caller in PHP.
- The receiver must match the declaring class exactly, even for arithmetic without property access. On a subclass, Zend executes the original caller and chooses any overrides. Each expansion has fresh local slots and its own return target. Arguments run in order even if unused. Overflow or an invalid read replays the outer PHP body, preserving the original error location and frames.

## Cross-class static calls

A counted loop inside a named class method can expand a call such as `\Shop\Tariff::line($i & 15)`. The other class may appear later in the same file or in a [linked module](../linked-calls/). Try the [pricing fixture](https://github.com/nWidart/phpc/blob/main/benchmarks/coverage/static_calls.php).

~~~sh
PHPC_ANALYSIS=1 PHPC_TRACE=1 target/release/phpc run benchmarks/coverage/static_calls.php 1
~~~

`Basket::total` reports one `effects.inlined_static_calls` site and a `shop\tariff::line` binding. The outer wrapper tests the integer loop bound before entering C. For zero or one planned iteration it runs the original body. For two or more, the extension checks each distinct binding once per entry. A skipped branch or early return can still mean fewer actual calls. The [measurements](../../benchmarks/reports/coverage-static-calls/) show a remaining cost for small loops. This rule applies with or without the [scalar entry rule](#scalar-entry-costs).

- Only a fully qualified class name and a literal method name qualify. The callee must be a directly declared public static method with one to four positional integer or string parameters, an integer result and a complete loop-free summary. Its free-function dependencies also need live bindings. A caller can expand up to 32 static sites within the instruction budget.
- The loop limit must be an unconditionally typed integer parameter. Single calls outside the loop, imports used as class names, dynamic names, `self::`, `parent::` and `static::` stay in PHP. Zend still dispatches the outer method and handles overrides.
- A missing class, incompatible method or overflow discards all native state. The original PHP body starts from its arguments, so only PHP can trigger an autoloader or throw a call error. A later invocation can use a newly loaded class.

## Scalar entry costs

By default the compiler leaves short scalar functions, methods and closures in Zend for direct calls. For these bodies, calling a native helper takes longer than running the PHP expression. Two one-line arrow functions called through PHP ran 61% slower with native entries than in stock PHP: 2.98 ms vs 1.85 ms per warm batch in the [December 18 re-run](https://github.com/nWidart/phpc/blob/main/benchmarks/rerun-2026-12-18.md#default-runner-and-dynamic-control). With the rule, the build had a warm p50 of 1.840 ms vs 1.836 ms for stock PHP.

Set `PHPC_COST_MODEL=0` **when compiling** to give every eligible function a native entry, for example to measure the native call boundary. `PHPC_COST_MODEL=1` names the default explicitly. Run the same command with both values to see which wrappers disappear.

~~~sh
PHPC_INSPECT_SKIPS=1 target/release/phpc inspect benchmarks/coverage/free_calls.php
PHPC_COST_MODEL=0 PHPC_INSPECT_SKIPS=1 target/release/phpc inspect benchmarks/coverage/free_calls.php
PHPC_TRACE=1 target/release/phpc run benchmarks/coverage/free_calls.php 1
~~~

The compiler counts operations after lowering. It skips a direct entry with at most four steps made up of `+`, `-`, `*`, bitwise `&`, `strlen($s)` and `ord($s[$i])`. Each length or byte read counts as one step. Summing two bytes takes three steps. Summing three takes five and keeps its native entry.

This rule leaves division, branches, loops, property reads and array lookups alone. It also preserves linked binding targets and callers that eliminate PHP calls, even when their expanded arithmetic fits the budget. With `PHPC_ANALYSIS=1`, `effects.inlined_functions` counts transitive free-function expansions. A missing count means zero.

In the example, `rate` and `direct` stay in PHP. The compiler still expands `rate` inside `line`, `pair` and `total`. Each of these has a native entry and can replay its original body on overflow. Selection happens after linking, so a single-file inspection can omit a wrapper that a multi-file application needs. A [training profile](../../guides/profile-guided/) records the setting and rejects a build that uses another value. Composer builds always apply the rule to selected vendor packages. Kernel numbers are local to the build. Always use its matching extension.

## Explaining skips

~~~sh
cargo build --locked
PHPC_INSPECT_SKIPS=1 target/debug/phpc inspect examples/demo.php 2>skips.json
~~~

Standard output keeps the usual array of selected kernels. The environment variable enables a separate JSON array on standard error for each frontend compilation. For the demo the report identifies `dispatch` by its source spelling and one-based declaration line.

~~~json
[{"function":"dispatch","line":14,"reason":"unsupported_signature"}]
~~~

| Reason | Meaning |
| --- | --- |
| `unsupported_header` | Missing or unrecognized strict file header |
| `unsupported_signature` | Declaration outside the supported signatures |
| `unsupported_body` | Body failed the arithmetic, control flow or resource checks |
| `inline_only` | Direct calls stay in PHP under the method or default scalar cost rule |
| `unresolved_method` | No eligible receiver or static method summary at this call site |
| `unresolved_call` | A call has no permitted target in this pass |
| `nested_scope` | Declaration inside an unsupported block or alternative control body |
| `unsupported_context` | No proven declaration boundary, for example after an attribute |
| `namespace_boundary` | Outside the first namespace |
| `declare_directive` | Beyond a subsequent compiler directive |

The report covers named declarations encountered by function and method discovery. A selected closure removed by the cost rule also appears as `inline_only`. Unsupported closures, imports, later PHP blocks and payload files are omitted. A skip is a compile-time decision. Use `PHPC_TRACE=1` during execution to distinguish native success from replay in Zend.

## String predicates

Typed string parameters and simple quoted literals support strict equality, strict inequality, `str_starts_with`, `str_ends_with`, `str_contains` and integer `strcmp`. Boolean returns and conditions support short-circuit `&&` and `||`. Use fully qualified builtins in namespaces. Escaped literals and loose comparisons stay in PHP. If a required builtin is disabled or replaced, the original PHP body runs, including its short-circuit behavior.

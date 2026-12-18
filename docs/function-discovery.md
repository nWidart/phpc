# Finding independent PHP functions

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
- After that prefix, discovery checks each named function independently, in source order. It retains the existing arithmetic, branch, loop and array guards. A later function cannot inline or be inlined by a caller in the same file. [Linked applications](linked-calls.md) can resolve explicitly qualified calls across files. A PHP caller can still dispatch to its compiled callee.
- Imports can change the meaning of even `intdiv`. After the prefix, a single-file build recognizes only explicitly qualified `\intdiv` as a call. Unqualified calls, forward references inside callers and JSON patterns stay in Zend.
- The scanner requires a declaration boundary and tracks both braces and PHP's alternative control syntax, including `if ... endif` and `switch ... endswitch`. It skips nested functions, closures, traits, anonymous classes, conditional declarations and attributed declarations. Token kinds distinguish literal string content from interpolation braces.
- Discovery stays inside the first namespace and the initial PHP block. A subsequent `declare` ends discovery even inside a method. On PHP 8.3 and 8.4 a tick directive there can cause observable callbacks during later functions. Files with `__halt_compiler()` stay entirely in Zend.

## Methods of named classes

An ordinary class can follow imports or statements. Zend resolves the call, checks visibility and binds the receiver. The compiler considers each method separately. Eligible methods can be static or instance methods, public, protected or private. They follow the strict integer rules above. Magic methods, array parameters, calls through `$this` or `static::`, and methods with observable effects stay in PHP. `inspect` identifies each selected method by its qualified class and method name.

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

The native helper takes the receiver from the calling Zend frame. It verifies the exact declaring class and ordinary object handlers. Every distinct read site checks live property metadata, rejects hooks, and requires an initialized integer slot. A subclass executing its parent's implementation, a lazy receiver, a proxy, an unset property, a reference or arithmetic overflow returns control to the original PHP body. No speculative property handler runs. An override can have its own compiled implementation.

Each read site retains the checked integer for the remainder of that invocation. A skipped branch or a loop with zero trips never reads its property. The compiler allows no object writes or observable calls in the region. All retained values die on return or replay. Methods with property reads cannot be inlined into free functions. `PHPC_ANALYSIS=1` reports `reads_properties` for these methods.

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
| `unresolved_call` | A call has no permitted target in this pass |
| `nested_scope` | Declaration inside an unsupported block or alternative control body |
| `unsupported_context` | No proven declaration boundary, for example after an attribute |
| `namespace_boundary` | Outside the first namespace |
| `declare_directive` | Beyond a subsequent compiler directive |

The report covers named declarations encountered by function and method discovery. It excludes anonymous functions, imports, later PHP blocks and payload files. A skip is a compile-time decision. Use `PHPC_TRACE=1` during execution to distinguish native success from replay in Zend.

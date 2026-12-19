---
title: How phpc works
description: How phpc selects PHP functions, compiles them to native code and lets Zend run the original PHP when a runtime check fails.
---

phpc reads PHP source without executing it, finds functions it can prove safe to compile, and generates a PHP extension with native versions of them. A small PHP wrapper calls the native version first. When a runtime check fails, the wrapper runs the original PHP code. Everything else runs in Zend unchanged. Zend still checks arguments, resolves calls and enforces return types.

:::note
Commands that call `target/release/phpc` run from a clone of the repository. If you installed phpc, call `phpc` instead.
:::

## What gets compiled

Start with a UTF-8 file containing `declare(strict_types=1);`. Good candidates include integer arithmetic, a counted loop, or a read-only `foreach` over integers, array fields or plain objects. Some methods of named classes and a [specific JSON checkout pattern](https://github.com/nWidart/phpc/tree/main/examples/checkout) also qualify.

PHP validates and tokenizes UTF-8 input without executing it. Rust recognizes consecutive functions immediately after `declare(strict_types=1);` and an optional first namespace declaration. Both bracketed and unbracketed namespaces work. After an unsupported declaration or statement, [independent function discovery](../function-discovery/) can still compile later top-level arithmetic functions. It skips nested and conditional declarations and does not inline same-file calls through a gap.

The compiler considers methods of named top-level classes independently. Zend handles entry dispatch, including visibility and overrides. A guarded body can [read declared integer properties](../function-discovery/#typed-property-reads), [inline calls on the same receiver](../function-discovery/#same-class-method-calls) and [expand public static helpers in loops](../function-discovery/#cross-class-static-calls). Trivial getters stay in Zend for direct calls. Dynamic method names, object writes, magic methods and arbitrary effects keep the body in PHP. `inspect` identifies each selected method by its qualified class and method name.

Eligible arithmetic functions take one to four parameters and return `int` on every path. In addition to `int` and an optional read-only `array`, the compiler can [infer integer paths](../linked-calls/) for nullable, mixed and untyped parameters after explicit guards.

- Decimal integer literals, parentheses, unary minus, `+`, `-`, `*` and bitwise `&`, with PHP precedence.
- [Runtime integer constants](../integer-reductions/#runtime-integer-constants) from simple names, including public constants of the called class.
- [Array key reads](../function-discovery/#array-key-reads) such as `$counts[$key] ?? 0` with integer results.
- Initialized locals and assignments using `=`, `+=`, `-=` and `*=`. Parameters are read-only.
- Integer remainder (`%` and `%=`) follows PHP sign rules. A zero divisor replays in Zend. See `examples/adler32.php` for a streaming checksum.
- Global `intdiv` and fully qualified `\intdiv`. Zero divisors, `PHP_INT_MIN` divided by `-1` and disabled builtins return control to Zend.
- Braced `if` statements with optional braced `else` and integer comparisons `<`, `<=`, `>`, `>=`, `===` or `!==`. Early returns work inside branches and loops. Every path that continues must initialize a local before it can be read.
- At most one loop at function scope for an integer result. A counted loop looks like `for ($i = 0; $i < $n; ++$i)`. The counter must be new, start at 0 or 1, use `<` or `<=` against a parameter and increment by one with prefix or postfix `++`. The body may update accumulators and define temporaries. A temporary first assigned in the loop cannot be read after it because the loop might run zero times.
- Alternatively, `foreach ($items as $item)` iterates by value in PHP order. Use [integer values](../integer-reductions/) directly, array fields such as `$item['quantity']` or plain `stdClass` properties such as `$item->quantity` throughout a loop. Names must be literal ASCII identifiers. A missing or non-integer field, a reference, a custom or lazy object, or an unexpected row type triggers replay in PHP. Only fields reached on the chosen path are checked.
- Positional calls to earlier eligible functions without loops in the same namespace. The compiler inlines their instructions, including checks on intermediate results and unused arguments. In a multi-file build, [guarded cross-file inlining](../linked-calls/) follows eligible free functions through up to eight cross-file calls. The outer region checks the live PHP definitions of all linked callees.

The compiler [tracks integer ranges after inlining](../linked-calls/#integer-range-analysis). It removes an overflow check only when the entire result range fits a signed 64-bit integer. Set `PHPC_ANALYSIS=1` during a build to see the inferred bounds, remaining checks and required function bindings. The [parcel example](https://github.com/nWidart/phpc/blob/main/examples/parcels/main.php) shows how a guard in a loop can prove arithmetic in other files safe.

A function or method returning `array` can [build a fresh list](../integer-reductions/#returning-a-list) of integer results across [sequential loops over typed properties](../integer-reductions/#sequential-loops-and-property-tables). It can also [preserve keys and filter mixed values](../integer-reductions/#preserving-keys-and-filtering-mixed-values) from a runtime array. The compiler discards the output and any intermediate table before replaying the original body.

A separate [JSON pattern](https://github.com/nWidart/phpc/blob/main/examples/checkout/README.md#native-dispatch) accepts one string and returns an integer. The compiler checks the complete decoder, validation loop and call to an earlier object reduction. It derives the field names, bounds and default from the source. `inspect` shows these and the zero-based consumer index under `schema` for `checked_json`.

A string-returning wrapper can encode that integer as a single JSON property followed by LF. The `checked_json_response` operation reports the decoder index and literal key under `response`. It returns a complete string to PHP before any output is written.

The reader matches escaped JSON keys and uses the last occurrence of each decoded name, just like PHP. Earlier values must still be valid JSON. If the final values fail validation, Zend runs the original PHP body to preserve error order and exception details. See the [checkout traces](https://github.com/nWidart/phpc/blob/main/examples/checkout/README.md#native-dispatch) and [duplicate key measurements](../../benchmarks/reports/checkout-duplicates/).

Writes to existing arrays, by-reference iteration, superglobals, dynamic calls inside the function and other effects keep the function in Zend. The compiler limits each function to 512 instructions after inlining and limits expression nesting to 64 levels. The parser accepts up to 32 nested branches and checks the depth of inlined branch trees separately. Zend can still invoke a compiled function dynamically.

### What inspect reports

The `inspect` command prints selected functions as JSON. It reports the trace label, qualified name, one-based declaration line and half-open byte range for replay. Simple binary functions show their actual operands. For `checked_region`, `checked_loop`, `checked_foreach` and `checked_array`, operands are the parameters in declaration order and the range spans the body statements. An empty JSON array means Zend handles everything.

Set `PHPC_INSPECT_SKIPS=1` to print skip reasons for skipped functions on stderr.

```sh
PHPC_INSPECT_SKIPS=1 phpc inspect script.php
```

An `inline_only` method still runs in PHP when called directly. Its body can become part of a larger native method, such as a loop calling a pricing helper on `$this`. The compiler checks the receiver before using that shortcut. Subclass overrides still run through Zend.

## Why keep the original body?

A compiled loop may encounter a missing field or overflow halfway through. It can discard its private state and let Zend run the original body from the beginning. That preserves PHP’s warnings and errors.

The generated extension returns null on overflow or a failed runtime check. The PHP wrapper calls a fully qualified helper in a namespace derived from the build inputs. This example shortens the generated namespace for display.

```php
return \Phpc_abc123\phpc_native_0($a, $b) ?: ($a + $b);
```

A zero result also runs the original expression. The helper has no PHP-visible effects, so PHP still evaluates the expression at most once and returns the same zero.

For larger bodies, the wrapper returns early on native success. A null result falls through to the original statements on their original source lines. Application code can still declare a global function named `phpc_native_0`. The extension and its actual functions remain visible to reflection. Zend handles binding, argument checks, dynamic calls, includes and return checks.

On PHP 8.4, a helper with up to three parameters also has a frameless handler. Zend compiles the wrapper's call to it as one `FRAMELESS_ICALL` instruction, without a call frame or argument copies. Dynamic calls, calls under an observer extension such as a profiler or debugger, and older PHP versions use the ordinary internal call with the same results.

```sh
target/release/phpc inspect examples/loops.php
PHPC_TRACE=1 target/release/phpc run examples/loops.php 50000
```

The [order example](https://github.com/nWidart/phpc/blob/main/examples/loops.php) computes 28,625,000 cents with one native call. A second order deliberately overflows. The original loop runs again in PHP and reports the return type error from `lineTotal`. Replay discards private integers and any unfinished output array. An overflow late in a loop can therefore cost nearly two passes. Long loops also poll for a pending VM interrupt every 1,024 iterations and return to Zend on detection. Exact signal timing and profiler events may differ.

[Trigger an overflow](../../tutorials/fallback/) or explore [function discovery](../function-discovery/), [cross-file calls](../linked-calls/) and [integer reductions](../integer-reductions/).

## PHP language compatibility

The [PHPT suite](https://github.com/nWidart/phpc/tree/main/compatibility) and its [PHPT driver](https://github.com/nWidart/phpc/blob/main/compatibility/README.md) compare stock PHP with `phpc run` and explicit VM bundles. Run `python3 compatibility/phpt.py` after building the release CLI. Add `--local` for physical filenames or `--embedded` to also test the linked executable. The suite includes 31 original cases and accepts selected, trusted tests from an external PHP checkout.

The tests measure PHP behavior independently of how much code runs natively, so passing a test doesn’t prove the function ran natively. Use `PHPC_TRACE=1` to check the actual call.

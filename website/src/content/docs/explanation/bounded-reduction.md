---
title: A counted reduction inside PHP
---

Set `PHPC_BOUNDED_REDUCTION=1` when invoking the compiler to try this
experimental lowering. It is off by default. Save this example as `fold.php`.

~~~php
<?php declare(strict_types=1);

function fold($n, mixed $seed): array {
    echo 'before';
    $sum = $seed;
    for ($i = 0; $i < $n; ++$i) {
        $sum += $i;
    }
    echo 'after';
    return [$sum, $i];
}

var_dump(fold(4, 7), fold(-1, 7), fold(4, '7'));
~~~

~~~sh
cargo build --locked
PHPC_BOUNDED_REDUCTION=1 target/debug/phpc inspect fold.php
PHPC_BOUNDED_REDUCTION=1 PHPC_TRACE=1 target/debug/phpc run fold.php
~~~

Inspection reports `checked_loop` with inputs `$n` and `$sum`. The replay
span starts at `for` and ends just after the loop's closing brace. The first
two calls trace `native` and return `[13, 4]` and `[7, 0]`. The string seed
traces `fallback` and PHP returns `[13, 4]`. Each call prints `beforeafter`
once. The switch is needed at build time only.

## Eligibility

The [parser](https://github.com/nWidart/phpc/blob/main/src/parser/reduction.rs) recognizes the complete example
shape in a strict file under the normal [discovery rules](../function-discovery/).
A named free function takes two by-value parameters in bound and seed order.
Each may be untyped, `mixed` or `int`. The return declaration may be omitted
or `array`. Names can vary. Both locals must be fresh, distinct from each
other and the parameters, and ordinary local variables.

Both literal string echoes, the copy from the seed and the final two-element
array stay in PHP. Only the braced zero-based loop with a strict upper bound,
prefix increment and single addition qualifies. References, globals, variable
variables, calls, local inspection, different updates, branches, transfers
and exception handlers in the function are outside this shape. A caller may
pass the same referenced value twice because Zend binds both arguments by
value. Zend also performs any declared parameter checks before the first echo.

## Replay contract

The helper accepts only two integer values and at most 65,536 trips. A
nonpositive integer bound makes zero trips. The cap limits native work only.
PHP retains its original behavior above the cap.

The [graph verifier](../cfg-replay/) checks definite assignment and replay
safety for this loop after the input guards. Checked addition and interrupt
polls can exit with private state. The helper checks for a pending VM interrupt
at entry, every 1,024 iterations starting at zero, and before returning. It
leaves delivery to Zend. Exact signal timing can differ.

A miss returns null. The wrapper leaves both original locals untouched and
runs the original loop at its original lines. PHP performs any conversion,
warning or exception there. An exception that leaves the loop also skips the
second echo. On success the wrapper assigns the returned integer and sets the
index to the positive bound or zero. The guard and assignments add no newlines.
The exact surrounding statements prevent observation of the wrapper's private
temporary. No general resumption inside arbitrary PHP code is available.

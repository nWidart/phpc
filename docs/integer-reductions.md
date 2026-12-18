# Integer reductions with foreach

A strict PHP function can reduce an array of integers in one native call. Save this example as `total.php`.

~~~php
<?php declare(strict_types=1);

function total(array $numbers, int $seed): int {
    $sum = $seed;
    foreach ($numbers as $number) {
        $sum += $number;
    }
    return $sum;
}

var_dump(total([], 5));
var_dump(total([8 => 4, 'last' => -2], 5));
var_dump(total([4, '2'], 5));
~~~

From the repository root, with matching `php` and `php-config` on your path, run

~~~sh
cargo build --locked
target/debug/phpc inspect total.php
PHPC_TRACE=1 target/debug/phpc run total.php
~~~

`inspect` reports `checked_foreach`. The first two calls trace `native` and return 5 and 7. The third traces `fallback` because the last value is a string. PHP adds the numeric string and returns 11.

## Eligible loops

Use a single by-value loop over a read-only array parameter. The function can have up to three other parameters of type `int` and must finish with one `int` return. The usual checked arithmetic, comparisons, branches, and eligible inline calls work inside the loop. Initialize accumulators before the loop so the empty array has a defined result.

The iteration variable must be fresh and read-only. Key bindings, by-reference iteration, mutations of the input, observable side effects and reads of loop-only variables after the loop stay in PHP. Each loop uses one representation throughout, even across branches. Integer reads cannot mix with array offsets or object properties. The separate field and JSON paths retain their existing checks.

## Replay in PHP

The native loop visits values in PHP iteration order, skipping deleted entries and ignoring keys. It checks each value before running the body, even if a branch would skip its use. A reference (including a reference to an integer), any other non-integer, arithmetic overflow or an exceptional division discards all partial results. Zend runs the original body from the beginning with the original arguments, preserving PHP conversions, warnings and exceptions. A late failure can therefore cost nearly two passes.

A subsequent `declare` directive, including `declare(ticks=1)`, stops function discovery so tick callbacks remain under Zend's control. The loop checks for a pending VM interrupt on the first value and every 1,024 values thereafter. Detection also triggers replay. Exact signal timing can differ from stock PHP.

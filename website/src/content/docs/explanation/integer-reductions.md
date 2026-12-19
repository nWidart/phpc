---
title: Integer reductions with foreach
---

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

## Returning a list

A strict function or method that returns `array` can build a new list with counted loops or by-value `foreach` loops. Start with a fresh local initialized to `[]`, append integer expressions inside the loop and finish with `return` of that local.

~~~php
<?php declare(strict_types=1);

function lineTotals(array $rows): array {
    $out = [];
    foreach ($rows as $row) {
        if ($row['qty'] > 0) {
            $out[] = $row['price'] * $row['qty'];
        }
    }
    return $out;
}

var_dump(lineTotals([['qty' => 0], ['qty' => 3, 'price' => 7]]));
var_dump(lineTotals([['qty' => 2, 'price' => '5']]));
~~~

Save this as `lines.php` and run the inspection and trace commands above with that filename. The operation is `checked_array`. The first call runs natively and returns `[21]`. The second replays in PHP and returns `[10]` because the price is a numeric string.

The list grows with each append. Empty inputs and filtered rows require no preallocation based on the input size. A successful call transfers the private array to PHP. A failed guard releases the entire partial array before replay, so even a late overflow can produce the float PHP would put in the list. Inputs keep their original keys and values. Appends assign consecutive integer keys starting at zero.

Reading or aliasing the output, arbitrary computed keys, early returns, arbitrary callbacks and nested loops keep the body in Zend. Only integer elements can enter the output.

## Preserving keys and filtering mixed values

When building a fresh array, a by-value `foreach` can copy each incoming key into the result. The input parameter can be `array`, `iterable`, `mixed` or untyped. Zend checks the declared parameter type before calling the helper. Only runtime arrays enter the native loop. Objects, iterators and invalid scalar inputs go to the original body before the helper visits any elements.

~~~php
<?php declare(strict_types=1);

function scores(iterable $rows): array {
    $out = [];
    foreach ($rows as $key => $score) {
        if (\is_int($score)) {
            $out[$key] = $score * 2;
        }
    }
    return $out;
}

$rows = ['08' => 3, 10 => '4', -2 => 5];
var_dump(scores($rows), scores(new ArrayIterator($rows)));
~~~

Both calls return `['08' => 6, -2 => 10]`. The first traces `native`. The iterator traces `fallback` and runs once in Zend. Use `$out[]` instead for consecutive integer keys. Both forms use PHP's insertion order, overwrite and next-index rules.

- Bind the key to a fresh variable and use it only as the direct output index. Changing the key keeps the loop in PHP. A separate form below can derive a new integer key from a constant.
- A braced `if` can test the row with `\is_int` or its negation. Read it as an integer only on the proven branch. A numeric string fails this test. Bare `is_int` is eligible in global code when function imports cannot redirect it. Disabled or replaced predicates replay through PHP.
- A reference element triggers replay even inside a filter. A failed operation anywhere in the loop releases the partial output. This also covers appending when the largest possible integer key is already in use.

## Runtime integer constants

A strict function can return `\constant($name)` from a string parameter. A method can also use `constant(static::class . '::' . $name)` to read a public integer constant on the class that received the call. The compiler looks up the current values on each call. It does not record build-machine values or cache misses.

~~~php
<?php declare(strict_types=1);

class Symbols {
    public const T_PLUS = 9;
    public function ids(array $names): array {
        $out = [];
        foreach ($names as $name) {
            if ($name[0] === 'T') {
                $out[\constant($name)] = constant(static::class . '::' . $name);
            }
        }
        return $out;
    }
}

define('T_PLUS', 43);
var_dump((new Symbols)->ids(['+', 'T_PLUS']));
~~~

This prints an array with key 43 and value 9. A first-byte test requires a nonempty string and a single ASCII byte in single quotes. Repeated integer keys keep their insertion position and take the last value.

Use simple ASCII identifiers. A missing, non-integer, deprecated or inaccessible constant, an unresolved class expression, a reference or a name containing `::` triggers replay. This leaves autoloading, warnings and exceptions to Zend. A bare call in a namespace checks for a local override. Function imports can prevent selection. Global `\constant` still checks that PHP provides the builtin.

## Sequential loops and property tables

An array builder can fill one table, then iterate it to produce its result.
For example, the first loop below preserves the input keys and the second
drops IDs whose translation is negative.

~~~php
<?php declare(strict_types=1);
class Dictionary {
    protected array $ids = ['a' => 1, 'b' => 0];
    protected array $translation = [-1, 42];

    public function entries(): array {
        $table = [];
        foreach ($this->ids as $key => $id) { $table[$key] = $id; }
        $out = [];
        foreach ($table as $key => $id) {
            $value = $this->translation[$id];
            if ($value < 0) { continue; }
            $out[$key] = $value;
        }
        return $out;
    }
}
var_dump((new Dictionary)->entries());
~~~

The result is `['a' => 42]`. The second `[]` initializer makes the first
local read-only. It can only supply a later by-value `foreach`. The two
arrays are private until return. A failed lookup or overflow discards both
and lets Zend rerun the original method, including any warnings. A loop
can run zero times, so its row and new temporaries cannot be read after it.

- Use sequential top-level loops. A counted loop can also use a decimal
  literal bound and write at the current counter. A by-value `foreach` can
  skip the rest of an iteration with plain `continue;`. Arithmetic stays
  checked across multiple loops and paths with `continue`.
- Array properties require an explicit `array` declaration in the method's
  class. The helper checks each reached slot once per call. Child objects
  must share the same public or protected slot, type and offset. A private
  slot on a child, a hook, a lazy object, a reference or an uninitialized
  slot triggers replay. Inlining an instance method still requires the
  exact class. Property writes and nested loops stay in PHP.
- A builder can write at a fully qualified integer constant key and use
  a public late-static integer constant or `ord(';')` as a value. The
  literal form of `ord` accepts one single-quoted ASCII byte. The helper
  checks builtin availability and namespace overrides.

The [PHP-Parser probe](https://github.com/nWidart/phpc/blob/main/benchmarks/coverage/apps/README.md#check-the-token-maps)
checks an unmodified method that combines all three loops.

## Replay in PHP

The integer reduction visits values in PHP iteration order, skipping deleted entries and ignoring keys. It checks each value before running the body, even if a branch would skip its use. A reference (including a reference to an integer), any other non-integer, arithmetic overflow or an exceptional division discards all partial results. Zend runs the original body from the beginning with the original arguments, preserving PHP conversions, warnings and exceptions. A late failure can therefore cost nearly two passes.

A subsequent `declare` directive, including `declare(ticks=1)`, stops function discovery so tick callbacks remain under Zend's control. The loop checks for a pending VM interrupt on the first value and every 1,024 values thereafter. Detection also triggers replay. Exact signal timing can differ from stock PHP.

## Measure warm execution

Run the [paired comparison](https://github.com/nWidart/phpc/blob/main/benchmarks/reductions.py) from the repository root with the usual PHP, Rust and C toolchain.

~~~sh
for mode in plain opcache jit; do
    python3 -B benchmarks/reductions.py --mode "$mode" > "/tmp/reductions-$mode.json" || exit 1
done
~~~

The [fixture](https://github.com/nWidart/phpc/blob/main/benchmarks/reductions.php) multiplies each integer by three and sums the products. It constructs the input once before timing. Each PHP process runs two untimed batches followed by one measured batch. Each of 20 rounds runs both stock PHP and a reusable hybrid build, alternating which goes first. Timings include the PHP caller, wrapper and any replay. They exclude process startup, array construction and output. The JIT mode uses PHP's tracing JIT in both processes. Activation does not establish whether PHP compiled a particular function.

The driver checks the actual PHP mode, error output, exit status, checksum and an untimed dispatch trace. For a late miss, the same array ends in a numeric string. It yields the same checksum but must trigger fallback. Timing failures are counted and cause a nonzero exit. The JSON reports raw batch times in nanoseconds, nearest-rank percentiles, maximum, wins, paired median savings per call and host load. Divide batch times by `calls` for the mean per call in each batch. These distributions cannot estimate the tail latency of individual calls.

### Local measurement on PHP 8.4.29

On macOS arm64, all 480 timed batches passed. Each time cell shows p50 / p95 / max in nanoseconds per call. Wins count pairs in which the hybrid build took less time. The 16-thread machine was heavily loaded, with one-minute load averages between 187 and 232 at mode boundaries. Treat these numbers as directional. Repeat on a quiet host before sizing workloads or setting thresholds.

| PHP mode | Values | Stock ns | Hybrid ns | Wins |
| --- | ---: | ---: | ---: | ---: |
| plain | 1 | 24.25 / 49.84 / 64.80 | 20.49 / 27.46 / 33.84 | 17/20 |
| plain | 16 | 117.61 / 294.12 / 818.05 | 37.70 / 80.06 / 107.29 | 20/20 |
| plain | 1024 | 5898.90 / 8157.62 / 10846.67 | 967.69 / 2036.23 / 9693.81 | 19/20 |
| plain | 1024 with replay | 5929.40 / 9351.15 / 11017.52 | 6922.38 / 13206.19 / 18204.15 | 3/20 |
| opcache | 1 | 19.15 / 79.83 / 103.98 | 16.82 / 72.79 / 154.34 | 12/20 |
| opcache | 16 | 108.38 / 321.67 / 975.75 | 32.80 / 66.49 / 73.20 | 20/20 |
| opcache | 1024 | 5558.88 / 33125.62 / 65168.27 | 957.56 / 1177.96 / 1361.27 | 20/20 |
| opcache | 1024 with replay | 5593.90 / 19969.40 / 68124.19 | 6588.71 / 8184.67 / 8724.48 | 4/20 |
| jit | 1 | 8.94 / 10.44 / 21.95 | 9.46 / 82.65 / 172.27 | 3/20 |
| jit | 16 | 33.96 / 66.14 / 116.74 | 21.90 / 26.83 / 60.92 | 19/20 |
| jit | 1024 | 1716.50 / 7563.54 / 18937.25 | 948.69 / 1319.56 / 2116.19 | 19/20 |
| jit | 1024 with replay | 1745.02 / 8289.23 / 19540.15 | 2732.46 / 50770.00 / 78352.83 | 2/20 |

Long integer loops benefited in every mode. A late numeric string cost the hybrid build an extra traversal, and one-element calls also lost to PHP's tracing JIT in most pairs. These results cover a warm arithmetic function. Application throughput, startup and request handling need separate measurements.

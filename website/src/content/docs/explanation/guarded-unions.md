---
title: Guarded integer unions
---

In a strict PHP file, phpc can compile a named function with an `int|string`
or `string|int` parameter when an explicit `is_int` test proves the value is
an integer before arithmetic. Use `\is_int` in a namespace so the call
cannot resolve to a local function.

```php
<?php declare(strict_types=1);
function increment(int|string $value): int {
    if (!\is_int($value)) { return 0; }
    return $value + 1;
}
var_dump(increment(3), increment('3'));
```

This prints `int(4)` and `int(0)`. Both branches can run natively. Zend
still checks the original signature before the body runs, so a strict
caller passing a float gets a `TypeError`. A numeric string stays a string.

The parser uses the same branch analysis as for guarded `mixed` parameters.
If both branches continue, the test alone cannot justify arithmetic after
they rejoin. Such functions stay in Zend. If the builtin has been replaced
or checked arithmetic overflows, phpc replays the original body in Zend.
This support excludes methods, closures and wider unions.

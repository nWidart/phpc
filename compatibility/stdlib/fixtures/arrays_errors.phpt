--TEST--
Invalid key/value counts and a throwing reducer stop at the offending item
--FILE--
<?php
try {
    array_combine(['a', 'b'], [1]);
} catch (ValueError $e) {
    echo $e->getMessage(), "\n";
}
try {
    array_reduce([2, 0, 3], function ($total, $n) {
        echo "$total/$n\n";
        return intdiv($total, $n);
    }, 12);
} catch (DivisionByZeroError $e) {
    echo $e::class;
}
?>
--EXPECT--
array_combine(): Argument #1 ($keys) and argument #2 ($values) must have the same number of elements
12/2
6/0
DivisionByZeroError

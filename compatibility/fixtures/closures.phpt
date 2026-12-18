--TEST--
Closure capture modes and independent static locals
--FILE--
<?php
function counter(int &$offset): Closure {
    return function () use (&$offset) {
        static $calls = 0;
        return ++$calls + $offset;
    };
}
$n = 3;
$initial = fn() => $n;
$a = counter($n);
$b = counter($n);
echo $a(), ',';
$n += 2;
echo $a(), ',', $b(), ',', $initial();
?>
--EXPECT--
4,7,6,3

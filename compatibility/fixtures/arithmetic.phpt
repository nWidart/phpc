--TEST--
Strict arithmetic, named arguments, dynamic calls and overflow replay
--FILE--
<?php
declare(strict_types=1);
function scale(int $n, int $factor): int {
    return $n * $factor;
}
$fn = 'scale';
echo $fn(factor: 7, n: -6), "\n";
try {
    scale(PHP_INT_MAX, 2);
} catch (TypeError $e) {
    echo $e::class, "\n";
}
?>
--EXPECT--
-42
TypeError

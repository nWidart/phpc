--TEST--
Final instance methods and strict parameter type errors
--FILE--
<?php
declare(strict_types=1);
final class Delta {
    public function subtract(int $left, int $right): int {
        return $left - $right;
    }
}
$d = new Delta();
echo $d->subtract(right: 4, left: 9), "\n";
try {
    $d->subtract('9', 4);
} catch (TypeError $e) {
    echo $e::class;
}
?>
--EXPECT--
5
TypeError

--TEST--
Counted loop with an inlined callee and a branch
--FILE--
<?php
declare(strict_types=1);
namespace Math;
function square(int $x): int { return $x * $x; }
function score(int $n): int {
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) {
        if ($i < 3) {
            $sum += square($i);
        } else {
            $sum -= $i;
        }
    }
    return $sum;
}
echo score(0), '/', score(3), '/', score(5);
?>
--EXPECT--
0/5/-2

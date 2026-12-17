<?php
declare(strict_types=1);

function add(int $a, int $b): int { return $a + $b; }
function multiply(int $a, int $b): int { return $a * $b; }

function batch(int $iterations): int
{
    $sum = 0;
    for ($i = 1; $i <= $iterations; ++$i) {
        $sum = add($sum, multiply($i & 255, 3));
    }
    return $sum;
}

if ($argc === 1) {
    echo batch(1), "\n";
}

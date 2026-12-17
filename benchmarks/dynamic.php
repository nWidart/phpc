<?php
declare(strict_types=1);

function batch(int $iterations): int
{
    $ops = [
        'add' => static fn(int $a, int $b): int => $a + $b,
        'multiply' => static fn(int $a, int $b): int => $a * $b,
    ];
    $sum = 0;
    for ($i = 1; $i <= $iterations; ++$i) {
        $sum = $ops['add']($sum, $ops['multiply']($i & 255, 3));
    }
    return $sum;
}

if ($argc === 1) {
    echo batch(1), "\n";
}

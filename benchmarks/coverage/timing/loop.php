<?php
declare(strict_types=1);

function sumRange(int $limit): int
{
    $sum = 0;
    for ($i = 0; $i < $limit; ++$i) {
        $sum += $i;
    }
    return $sum;
}

if (sumRange(1000000) !== 499999500000) {
    throw new RuntimeException('Unexpected sum');
}
echo "ok\n";

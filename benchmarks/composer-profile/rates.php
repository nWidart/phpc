<?php
declare(strict_types=1);

namespace Shipping;

function domestic(array $weights): int
{
    $sum = 0;
    foreach ($weights as $weight) {
        $sum += $weight * 3;
    }
    return $sum;
}

function express(array $weights): int
{
    $sum = 0;
    foreach ($weights as $weight) {
        $sum += $weight * 7;
    }
    return $sum;
}

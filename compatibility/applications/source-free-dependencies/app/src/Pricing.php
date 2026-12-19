<?php

declare(strict_types=1);

namespace App;

final class Pricing
{
    // Eligible for a native kernel. Overflow replays this PHP body in Zend.
    public function subtotal(int $unit, int $count): int
    {
        $sum = 0;
        for ($i = 0; $i < $count; ++$i) {
            $sum += $unit;
        }
        return $sum;
    }
}

<?php

declare(strict_types=1);

namespace App\Services;

final class Pricing
{
    public function total(int $unit, int $quantity): int
    {
        return $unit * $quantity;
    }
}

<?php

declare(strict_types=1);

namespace App;

final class SeatPlan
{
    public function capacity(int $rows, int $width): int
    {
        return $rows * $width;
    }
}

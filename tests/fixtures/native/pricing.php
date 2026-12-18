<?php
declare(strict_types=1);
namespace Pricing;

function fee(int $quantity): int {
    return $quantity + 2;
}

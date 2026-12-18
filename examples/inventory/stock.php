<?php
declare(strict_types=1);

namespace Inventory;

function available(int $onHand, int $reserved): int
{
    if ($onHand <= $reserved) {
        return 0;
    }

    return $onHand - $reserved;
}

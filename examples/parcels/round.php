<?php
declare(strict_types=1);

namespace Parcel;

function roundUp(mixed $grams): int
{
    if (!\is_int($grams)) {
        return 0;
    }
    return $grams + 499;
}

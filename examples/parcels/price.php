<?php
declare(strict_types=1);

namespace Parcel;

function price(int $grams): int
{
    return 125 + 625 * \Parcel\blocks($grams);
}

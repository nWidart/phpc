<?php
declare(strict_types=1);

namespace Parcel;

function blocks(?int $grams): int
{
    if ($grams === null) {
        return 0;
    }
    return \intdiv(\Parcel\roundUp($grams), 500);
}

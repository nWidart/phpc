<?php
declare(strict_types=1);

function shippingTotal(array $weights): int
{
    $total = 0;
    foreach ($weights as $grams) {
        if ($grams < 1) {
            return -1;
        }
        if ($grams > 30000) {
            return -1;
        }
        $total += \Parcel\price($grams);
    }
    return $total;
}

require __DIR__.'/price.php';
require __DIR__.'/blocks.php';
require __DIR__.'/round.php';

foreach ([[1, 500, 501, 30000], [], [301, 30001]] as $batch) {
    echo shippingTotal($batch), PHP_EOL;
}

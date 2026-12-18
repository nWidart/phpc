<?php
declare(strict_types=1);

function weighted(array $numbers): int
{
    $sum = 0;
    foreach ($numbers as $number) {
        $sum += $number * 3;
    }
    return $sum;
}

// warm.php includes this file before starting the timer.
$count = (int) get_cfg_var('phpc.count');
$numbers = range(1, $count);
if (get_cfg_var('phpc.replay')) {
    $numbers[$count - 1] = (string) $count;
}

function batch(int $iterations): int
{
    global $numbers;
    $checksum = 0;
    for ($i = 0; $i < $iterations; ++$i) {
        $checksum += weighted($numbers);
    }
    return $checksum;
}

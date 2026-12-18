<?php
declare(strict_types=1);

function replenishment(array $bins, mixed $target, ?int $limit): int
{
    if (!is_int($target)) {
        return -1;
    }
    if ($limit === null) {
        return 0;
    }

    $missing = 0;
    foreach ($bins as $bin) {
        $units = \Inventory\available($bin['stock'], $bin['reserved']);
        if ($units < $target) {
            $missing += $target - $units;
            if ($missing >= $limit) {
                return $limit;
            }
        }
    }
    return $missing;
}

require __DIR__.'/stock.php';

$bins = [
    ['stock' => 12, 'reserved' => 5],
    ['stock' => 2, 'reserved' => 3],
    ['stock' => 9, 'reserved' => 0],
];
foreach ([[10, 20], [10, 5], ['10', 5], [10, null]] as [$target, $limit]) {
    echo replenishment($bins, $target, $limit), PHP_EOL;
}

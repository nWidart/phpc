<?php
declare(strict_types=1);

function lineTotal(int $price, int $quantity, int $discount): int
{
    return $price * $quantity - $discount;
}

function orderTotal(int $lines): int
{
    $total = 0;
    for ($i = 0; $i < $lines; ++$i) {
        $total += lineTotal(100 + ($i & 7), 1 + ($i & 3), $i & 1);
    }
    return $total;
}

$lines = max(1, min(100000, (int) ($_GET['lines'] ?? 64)));
header('Content-Type: application/json');
echo json_encode(['lines' => $lines, 'total' => orderTotal($lines)]);

<?php
declare(strict_types=1);

// Amounts in cents. Compute a series of purchases with varying quantities.
function lineTotal(int $quantity, int $price, int $fee): int
{
    $subtotal = $quantity * $price;
    return $subtotal + $fee;
}

function orderTotal(int $lines, int $price, int $fee): int
{
    $total = 0;
    for ($i = 0; $i < $lines; ++$i) {
        $quantity = 1 + ($i & 7);
        $total += lineTotal($quantity, $price, $fee);
    }
    return $total;
}

$lines = (int) ($argv[1] ?? 50000);
echo orderTotal($lines, 125, 10), " cents\n";
try {
    orderTotal(2, PHP_INT_MAX, 0);
} catch (TypeError $error) {
    echo $error->getMessage(), "\n";
}

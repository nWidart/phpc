--TEST--
Sparse keys and a referenced element in a read-only reduction
--FILE--
<?php
declare(strict_types=1);
function subtotal(array $rows): int {
    $sum = 0;
    foreach ($rows as $row) {
        $sum += $row['price'] * $row['units'];
    }
    return $sum;
}
$rows = [8 => ['price' => 3, 'units' => 4], 'last' => ['price' => 5, 'units' => 2]];
echo subtotal($rows), "\n";
$price = &$rows[8]['price'];
$price = 7;
echo subtotal($rows);
?>
--EXPECT--
22
38

--TEST--
Array callbacks preserve keys, stable ties and indirect calls to a strict function
--FILE--
<?php
declare(strict_types=1);

function fee(int $units): int {
    return $units * 3 + 1;
}

$fees = array_map('fee', ['09' => 3, 5 => 1, 'x' => 3, 8 => 2]);
uasort($fees, fn($a, $b) => $a <=> $b);
foreach ($fees as $key => $value) {
    echo gettype($key), "[$key]=$value\n";
}
echo array_reduce($fees, fn($sum, $value) => $sum + $value, 0);
?>
--EXPECT--
integer[5]=4
integer[8]=7
string[09]=10
string[x]=10
31

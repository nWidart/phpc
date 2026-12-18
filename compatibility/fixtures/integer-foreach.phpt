--TEST--
A later integer reduction preserves insertion order and PHP replay
--FILE--
<?php
declare(strict_types=1);
function label(string $text): string { return strtoupper($text); }
echo label('values'), "\n";
function digits(array $numbers): int {
    $result = 0;
    foreach ($numbers as $number) {
        $result = $result * 10 + $number;
    }
    return $result;
}
$numbers = [7 => 3, 5 => 8, 'last' => 6];
unset($numbers[5]);
$numbers[1] = 9;
echo digits([]), ' ', digits($numbers), "\n";
$ref =& $numbers['last'];
$ref = '4';
echo digits($numbers), ' ', gettype($ref), "\n";
try {
    digits([1, PHP_INT_MAX]);
} catch (TypeError $exception) {
    echo get_class($exception), ' ', digits([1,2]), "\n";
}
?>
--EXPECT--
VALUES
0 369
349 string
TypeError 12

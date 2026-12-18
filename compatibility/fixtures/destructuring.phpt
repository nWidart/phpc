--TEST--
Keyed list assignment by reference and nested unpacking
--FILE--
<?php
$pair = ['key' => 'n', 'values' => [10, 20]];
['key' => $label, 'values' => [&$first, $second]] = $pair;
$first += 5;
$second += 5;
echo $label, '/', implode(',', $pair['values']), '/', $second;
?>
--EXPECT--
n/15,20/25

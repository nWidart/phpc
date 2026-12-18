--TEST--
Copy-on-write arrays retain references while unaliased fields split
--FILE--
<?php
$value = 2;
$a = ['x' => &$value, 'y' => 3];
$b = $a;
foreach ($b as &$item) {
    $item *= 2;
}
unset($item);
echo implode(',', $a), '/', implode(',', $b), '/', $value;
?>
--EXPECT--
4,3/4,6/4

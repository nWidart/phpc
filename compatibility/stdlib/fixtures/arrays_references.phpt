--TEST--
Array copies preserve explicit references through a walk and a splice
--FILE--
<?php
$shared = 4;
$rows = ['left' => &$shared, 9 => 7, 'right' => &$shared];
$copy = $rows;
array_walk($copy, function (&$value) { $value++; });
$removed = array_splice($copy, 1, 1, [12, 13]);
echo implode(',', $removed), "\n";
echo implode(',', array_keys($copy)), "\n";
$copy['right'] = 42;
echo implode(',', $rows), "\n", implode(',', $copy), "\n", $shared;
?>
--EXPECT--
8
left,0,1,right
42,7,42
42,12,13,42
42

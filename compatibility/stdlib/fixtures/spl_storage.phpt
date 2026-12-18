--TEST--
Object keys use identity and cloned storage separates updates and removals
--EXTENSIONS--
SPL
--FILE--
<?php
$a = (object) ['id' => 10];
$b = clone $a;
$items = new SplObjectStorage();
$items[$a] = 'first';
$items[$b] = 'second';
$copy = clone $items;
unset($copy[$a]);
$copy[$b] = 'changed';
var_dump(count($items), count($copy), isset($copy[$a]), isset($copy[clone $b]));
echo $items[$a], '/', $items[$b], '/', $copy[$b];
?>
--EXPECT--
int(2)
int(1)
bool(false)
bool(false)
first/second/changed

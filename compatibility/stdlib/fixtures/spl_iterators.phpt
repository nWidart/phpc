--TEST--
Recursive and filtering iterators retain depth, leaf keys and slice boundaries
--EXTENSIONS--
SPL
--FILE--
<?php
$tree = new RecursiveArrayIterator(['a' => [4, 'b' => [5, 6]], 'c' => 7, 'd' => 9]);
$leaves = new RecursiveIteratorIterator($tree);
$odd = new CallbackFilterIterator($leaves, fn($v) => $v % 2 === 1);
foreach (new LimitIterator($odd, 1, 2) as $key => $value) {
    echo $leaves->getDepth(), "/$key=$value\n";
}
$leaves->rewind();
echo $leaves->getDepth(), '/', $leaves->current();
?>
--EXPECT--
0/c=7
0/d=9
1/4

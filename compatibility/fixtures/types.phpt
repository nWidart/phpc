--TEST--
Intersection and union types, weak coercion and strict match
--FILE--
<?php
function size((Countable&IteratorAggregate)|int $items): int {
    return is_int($items) ? $items : count($items);
}
echo size(new ArrayObject(['x', 'y'])), '/', size('03'), "\n";
try {
    echo match ('3') { 3 => 'wrong' };
} catch (UnhandledMatchError $e) {
    echo $e::class;
}
?>
--EXPECT--
2/3
UnhandledMatchError

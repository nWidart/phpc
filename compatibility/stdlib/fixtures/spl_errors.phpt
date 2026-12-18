--TEST--
An empty queue throws and remains usable, invalid fixed-array writes leave the value intact
--EXTENSIONS--
SPL
--FILE--
<?php
$queue = new SplQueue();
try {
    $queue->dequeue();
} catch (RuntimeException $e) {
    echo $e->getMessage(), "\n";
}
$queue->enqueue('one');
$queue->enqueue('two');
echo $queue->dequeue(), '/', $queue->bottom(), "\n";
$fixed = SplFixedArray::fromArray([7]);
try {
    $fixed[1] = 9;
} catch (RuntimeException $e) {
    echo $e->getMessage(), "\n";
}
echo count($fixed), '/', $fixed[0];
?>
--EXPECT--
Can't shift from an empty datastructure
one/two
Index invalid or out of range
1/7

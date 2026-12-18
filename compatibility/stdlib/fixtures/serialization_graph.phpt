--TEST--
References and object cycles survive a round trip independently of the original
--FILE--
<?php
$value = 3;
$node = (object) ['name' => 'A'];
$node->next = $node;
$data = [&$value, &$value, $node, $node];
$copy = unserialize(serialize($data), ['allowed_classes' => [stdClass::class]]);
$copy[0] = 7;
$copy[2]->name = 'B';
echo $copy[1], '/', $value, '/', $copy[3]->next->name, '/', $node->name, "\n";
var_dump($copy[2] === $copy[3], $copy[2] === $copy[2]->next, $copy[2] === $node);
?>
--EXPECT--
7/3/B/A
bool(true)
bool(true)
bool(false)

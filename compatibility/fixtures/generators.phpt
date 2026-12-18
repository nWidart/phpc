--TEST--
Delegated generator forwards send, return and finally
--FILE--
<?php
function inner(): Generator {
    try {
        $v = yield 'key' => 'ready';
        return $v * 2;
    } finally {
        echo "closed\n";
    }
}
function outer(): Generator {
    return (yield from inner()) + 1;
}
$g = outer();
echo $g->key(), '=', $g->current(), "\n";
$g->send(9);
echo $g->getReturn();
?>
--EXPECT--
key=ready
closed
19

--TEST--
Finally during return and chained exceptions
--FILE--
<?php
function unwind(): string {
    try {
        throw new LogicException('first');
    } catch (LogicException $e) {
        throw new RuntimeException('next', previous: $e);
    } finally {
        echo 'inner/';
    }
}
function describe(): string {
    try {
        return unwind();
    } catch (RuntimeException $e) {
        return $e->getPrevious()->getMessage() . '/' . $e->getMessage();
    } finally {
        echo 'outer/';
    }
}
echo describe();
?>
--EXPECT--
inner/outer/first/next

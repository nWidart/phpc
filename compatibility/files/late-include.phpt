--TEST--
An invalid include raises a catchable parse error when the require runs
--FILE--
<?php
echo "entry\n";
try {
    require __DIR__ . '/resources/invalid.inc';
} catch (ParseError $error) {
    echo basename($error->getFile()), ' line ', $error->getLine(), "\n";
} finally {
    echo "cleanup\n";
}
--EXPECT--
entry
invalid.inc line 2
cleanup

--TEST--
Negative control - a wrong expectation must fail before running candidates
--FILE--
<?php
echo strlen("a\0b");
?>
--EXPECT--
2

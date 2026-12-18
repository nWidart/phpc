--TEST--
The test module stays out of an undeclared case sharing the same invocation
--SKIPIF--
<?php
if (extension_loaded('zend_test')) exit(2);
?>
--FILE--
<?php
var_dump(extension_loaded('zend_test'));
?>
--CLEAN--
<?php
if (extension_loaded('zend_test')) exit(3);
?>
--EXPECT--
bool(false)

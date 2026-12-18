--TEST--
The test module reaches helpers and applications, but case INI only reaches applications
--EXTENSIONS--
zend_test
--INI--
zend_test.quantity_value=42
--SKIPIF--
<?php
if (ini_get('zend_test.quantity_value') !== '0') exit(2);
?>
--FILE--
<?php
var_dump(extension_loaded('zend_test'), ini_get('zend_test.quantity_value'));
?>
--CLEAN--
<?php
if (ini_get('zend_test.quantity_value') !== '0') exit(3);
?>
--EXPECT--
bool(true)
string(2) "42"

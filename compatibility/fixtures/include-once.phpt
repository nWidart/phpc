--TEST--
A sibling module is loaded only once through two equivalent paths
--FILE--
<?php
require_once __DIR__ . '/includes/message.inc';
include_once __DIR__ . DIRECTORY_SEPARATOR . 'includes/./message.inc';
echo message();
?>
--EXPECTF--
count=%r[1-9][0-9]%r%0units

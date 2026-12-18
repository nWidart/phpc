--TEST--
A compile error can match stock diagnostics without executing a VM bundle
--FILE--
<?php
function broken() { break; }
--EXPECTF--
Fatal error: 'break' not in the 'loop' or 'switch' context in %s on line 2

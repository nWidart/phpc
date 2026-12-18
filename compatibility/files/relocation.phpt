--TEST--
Relocated PHP reads resources and its own payload, then persists a runtime file
--FILE--
<?php
require_once __DIR__ . '/resources/read.inc';
include_once __DIR__ . '/resources/./read.inc';
$payload = trim(substr(file_get_contents(__FILE__), __COMPILER_HALT_OFFSET__));
$state = __DIR__ . '/state.txt';
if (file_exists($state)) throw new Exception('state carried between modes');
file_put_contents($state, greeting() . ' ' . $payload);
echo file_get_contents($state), PHP_EOL;
__halt_compiler();from the payload
--CLEAN--
<?php unlink(__DIR__ . '/state.txt'); ?>
--EXPECT--
hello from the payload

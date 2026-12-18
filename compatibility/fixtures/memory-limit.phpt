--TEST--
A fixed allocation exceeding a fixed limit preserves the fatal diagnostic
--INI--
memory_limit=16M
--FILE--
<?php
echo "before\n";
$value = str_repeat('x', 32 * 1024 * 1024);
echo "unreachable\n";
--EXPECTF--
before

Fatal error: Allowed memory size of 16777216 bytes exhausted (tried to allocate %d bytes) in %s on line 3

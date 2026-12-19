--TEST--
Source-free VM omits an unread payload after literal output
--FILE--
<?php echo "ok\n"; __halt_compiler();<?php echo "payload\n", __FILE__, $argv[0];
--EXPECT--
ok

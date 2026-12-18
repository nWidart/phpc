--TEST--
Nonzero exit, shutdown callback and object destruction order
--FILE--
<?php
class Guard { function __destruct() { echo "destruct\n"; } }
$g = new Guard();
register_shutdown_function(fn() => print "shutdown\n");
echo "exit\n";
exit(17);
?>
--EXPECT--
exit
shutdown
destruct

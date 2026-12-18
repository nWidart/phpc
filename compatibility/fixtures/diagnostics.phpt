--TEST--
Compile and runtime warnings precede an evaluation error
--FILE--
<?php
echo "\542\n";
trigger_error('after scan', E_USER_WARNING);
eval('-');
?>
--EXPECTF--
Warning: Octal escape sequence overflow \542 is greater than \377 in %s on line 2
b

Warning: after scan in %s on line 3

Parse error: syntax error, unexpected end of file in %s(4) : eval()'d code on line 1

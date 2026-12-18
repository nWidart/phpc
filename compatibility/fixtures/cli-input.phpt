--TEST--
Per-case directives, literal arguments, standard input and cleanup
--INI--
precision=5
zend.assertions=1
--ARGS--
"two words" --flag '$literal'
--STDIN--
payload
--FILEEOF--
<?php
assert(ini_get('precision') === '5');
echo 1 / 3, '|', implode('|', array_slice($argv, 1)), '|', trim(stream_get_contents(STDIN));
file_put_contents('marker', 'ok');
?>!
--CLEAN--
<?php
if (file_get_contents('marker') !== 'ok') exit(2);
unlink('marker');
?>
--EXPECT--
0.33333|two words|--flag|$literal|payload!

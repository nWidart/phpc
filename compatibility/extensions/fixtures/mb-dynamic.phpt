--TEST--
A dynamically selected multibyte function counts code points after an encoding error
--EXTENSIONS--
mbstring
--ARGS--
mb_strlen
--FILE--
<?php
$length = $argv[1];
try {
    $length('a', 'unknown-encoding');
} catch (ValueError $error) {
    echo get_class($error), "\n";
}
echo $length("café🍐", 'UTF-8'), "\n";
--EXPECT--
ValueError
5

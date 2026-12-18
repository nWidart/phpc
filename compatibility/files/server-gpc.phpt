--TEST--
Omitting S from variables_order keeps CLI entry fields absent
--INI--
variables_order=GPC
--FILE--
<?php
foreach (['PHP_SELF', 'SCRIPT_NAME', 'SCRIPT_FILENAME', 'PATH_TRANSLATED'] as $name) {
    if (array_key_exists($name, $_SERVER)) {
        throw new RuntimeException("unexpected $name");
    }
}
echo "ok\n";
?>
--EXPECT--
ok

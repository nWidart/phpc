--TEST--
Empty separator, invalid offset and malformed hex report distinct errors
--FILE--
<?php
foreach ([fn() => explode('', 'abc'), fn() => strpos('abc', 'a', 4)] as $call) {
    try {
        $call();
    } catch (ValueError $e) {
        echo $e->getMessage(), "\n";
    }
}
var_dump(hex2bin('f0g0'));
?>
--EXPECTF--
explode(): Argument #1 ($separator) %rcannot|must not%r be empty
strpos(): Argument #3 ($offset) must be contained in argument #1 ($haystack)

Warning: hex2bin(): Input string must be hexadecimal string in %sstrings_errors.php on line 9
bool(false)

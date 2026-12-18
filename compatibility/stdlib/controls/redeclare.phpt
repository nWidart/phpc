--TEST--
Negative control - redeclaring an internal function must not count as VM execution
--FILE--
<?php
function strlen(string $value): int {
    return 0;
}
?>
--EXPECTF--
Fatal error: Cannot redeclare %r(function )?%rstrlen() in %sredeclare.php on line 2

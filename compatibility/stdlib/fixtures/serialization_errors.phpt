--TEST--
Truncated data warns and returns false, closure serialization throws, valid false is silent
--FILE--
<?php
set_error_handler(function ($severity, $message) {
    echo "$severity/$message\n";
    return true;
});
var_dump(unserialize('i:5'));
var_dump(unserialize('b:0;'));
restore_error_handler();
try {
    serialize(fn() => 5);
} catch (Exception $e) {
    echo $e->getMessage();
}
?>
--EXPECT--
2/unserialize(): Error at offset 0 of 3 bytes
bool(false)
bool(false)
Serialization of 'Closure' is not allowed

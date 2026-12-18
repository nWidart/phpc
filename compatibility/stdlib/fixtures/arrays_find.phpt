--TEST--
PHP 8.4 array search short-circuits and distinguishes a null match by key
--SKIPIF--
<?php if (PHP_VERSION_ID < 80400) echo 'skip array_find requires PHP 8.4'; ?>
--FILE--
<?php
$items = ['x' => 0, 'y' => null, 'z' => 3];
$match = function ($value, $key) {
    echo $key;
    return $value === null;
};
var_dump(array_find($items, $match));
var_dump(array_find_key($items, $match));
var_dump(array_any($items, 'is_string_value'), array_all($items, fn($v) => $v !== null));

function is_string_value($value, $key) {
    return is_string($value);
}
?>
--EXPECT--
xyNULL
xystring(1) "y"
bool(false)
bool(false)

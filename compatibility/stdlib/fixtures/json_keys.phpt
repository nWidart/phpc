--TEST--
Duplicate decoded keys, big integers, surrogate pairs and float preservation
--EXTENSIONS--
json
--FILE--
<?php
$raw = '{"n":1,"\u006e":2,"id":18446744073709551616,"face":"\ud83d\ude00","cost":3.0}';
$row = json_decode($raw, true, 8, JSON_BIGINT_AS_STRING | JSON_THROW_ON_ERROR);
echo json_encode($row, JSON_UNESCAPED_UNICODE | JSON_PRESERVE_ZERO_FRACTION | JSON_THROW_ON_ERROR);
?>
--EXPECT--
{"n":2,"id":"18446744073709551616","face":"😀","cost":3.0}

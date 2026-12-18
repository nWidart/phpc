--TEST--
Depth, UTF-16 and partial encoding errors leave observable last-error state
--EXTENSIONS--
json
--FILE--
<?php
var_dump(json_validate('[[0]]', 2), json_last_error());
try {
    json_decode('"\ud800"', false, 8, JSON_THROW_ON_ERROR);
} catch (JsonException $e) {
    echo $e->getCode(), '/', json_last_error(), "\n";
}
echo json_encode([INF, "\xff"], JSON_PARTIAL_OUTPUT_ON_ERROR | JSON_THROW_ON_ERROR), '/', json_last_error(), "\n";
var_dump(json_validate('null'), json_last_error());
?>
--EXPECT--
bool(false)
int(1)
10/1
[0,null]/5
bool(true)
int(0)

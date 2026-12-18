--TEST--
JSON exceptions retain the throwing filename and its byte length
--FILE--
<?php
try {
    json_decode('{', true, 512, JSON_THROW_ON_ERROR);
} catch (JsonException $error) {
    var_dump($error->getFile());
}
--EXPECTF--
string(%d) "%sexception-file.php"

--TEST--
JsonSerializable dispatch and invalid UTF-8 exception
--EXTENSIONS--
json
--FILE--
<?php
class Packet implements JsonSerializable {
    public function jsonSerialize(): array {
        return ['n' => 4];
    }
}
echo json_encode(new Packet(), JSON_THROW_ON_ERROR), "\n";
try {
    json_encode("\xff", JSON_THROW_ON_ERROR);
} catch (JsonException $e) {
    echo $e::class, '/', $e->getCode();
}
?>
--EXPECTREGEX--
\{"n":4\}\nJsonException/5

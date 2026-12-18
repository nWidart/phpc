--TEST--
Serialization hooks preserve binary data and class restrictions suppress reconstruction
--FILE--
<?php
class Envelope {
    public function __construct(private string $data) {}
    public function __serialize(): array {
        return ['hex' => bin2hex($this->data)];
    }
    public function __unserialize(array $fields): void {
        echo "restored\n";
        $this->data = hex2bin($fields['hex']);
    }
    public function data(): string {
        return $this->data;
    }
}
$payload = serialize(new Envelope("A\0\xff"));
echo $payload, "\n";
echo get_class(unserialize($payload, ['allowed_classes' => false])), "\n";
$object = unserialize($payload, ['allowed_classes' => [Envelope::class]]);
echo bin2hex($object->data());
?>
--EXPECT--
O:8:"Envelope":1:{s:3:"hex";s:6:"4100ff";}
__PHP_Incomplete_Class
restored
4100ff

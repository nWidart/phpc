--TEST--
PHP 8.4 backed property hook and virtual property
--SKIPIF--
<?php if (PHP_VERSION_ID < 80400) echo "skip requires PHP 8.4"; ?>
--FILE--
<?php
final class Handle {
    public string $name {
        set => strtolower(trim($value));
    }
    public string $tag {
        get => '@' . $this->name;
    }
}
$h = new Handle();
$h->name = ' Ada ';
echo $h->tag;
?>
--EXPECT--
@ada

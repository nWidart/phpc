--TEST--
Reflection on promoted properties and repeated attributes preserves argument order and defaults
--EXTENSIONS--
Reflection
--FILE--
<?php
#[Attribute(Attribute::TARGET_PROPERTY | Attribute::IS_REPEATABLE)]
class Label {
    public function __construct(public string $value) {}
}
class Row {
    public function __construct(
        #[Label('code'), Label(value: 'SKU')]
        public readonly string $id = 'none',
    ) {}
}
$class = new ReflectionClass(Row::class);
$id = $class->getProperty('id');
var_dump($id->isPromoted(), $id->isReadOnly());
foreach ($id->getAttributes(Label::class) as $attribute) {
    echo array_key_first($attribute->getArguments()), '/', $attribute->newInstance()->value, "\n";
}
echo $id->getValue($class->newInstance()), '/', $id->getValue($class->newInstanceArgs(['id' => 'A']));
?>
--EXPECT--
bool(true)
bool(true)
0/code
value/SKU
none/A

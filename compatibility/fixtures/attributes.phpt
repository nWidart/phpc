--TEST--
Repeatable attributes and parameter reflection
--FILE--
<?php
#[Attribute(Attribute::TARGET_PARAMETER | Attribute::IS_REPEATABLE)]
class Label {
    public function __construct(public readonly string $name) {}
}
function tagged(#[Label('a'), Label(name: 'b')] int|string $id = 12) {}
$p = (new ReflectionFunction('tagged'))->getParameters()[0];
foreach ($p->getAttributes() as $a) {
    echo $a->newInstance()->name;
}
echo '/', $p->getDefaultValue();
?>
--EXPECT--
ab/12

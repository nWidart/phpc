--TEST--
Invoking an instance method without a receiver or with a bad argument never enters the body
--EXTENSIONS--
Reflection
--FILE--
<?php
class Meter {
    public function read(int $step): int {
        echo "entered\n";
        return $step + 1;
    }
}
$method = new ReflectionMethod(Meter::class, 'read');
foreach ([[null, 1], [new Meter(), []], [new Meter(), 4]] as [$object, $step]) {
    try {
        echo $method->invoke($object, $step), "\n";
    } catch (ReflectionException | TypeError $e) {
        echo $e::class, "\n";
    }
}
?>
--EXPECT--
ReflectionException
TypeError
entered
5

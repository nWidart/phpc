--TEST--
Reflection preserves the original function signature, source range and named invocation
--EXTENSIONS--
Reflection
--FILE--
<?php
declare(strict_types=1);

function quantity(int $boxes, int $size): int
{
    return $boxes * $size;
}

$function = new ReflectionFunction('quantity');
echo $function->getFileName(), '/', $function->getStartLine(), '-', $function->getEndLine(), "\n";
foreach ($function->getParameters() as $parameter) {
    echo $parameter->getName(), '/', $parameter->getType(), "\n";
}
echo $function->getReturnType(), '/', $function->invokeArgs(['size' => 6, 'boxes' => 7]);
?>
--EXPECTF--
%sreflection_function.php/4-7
boxes/int
size/int
int/42

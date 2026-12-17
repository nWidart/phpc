<?php
declare(strict_types=1);

function add(int $a, int $b): int
{
    return $a + $b;
}

require __DIR__ . '/vendor/autoload.php';

echo "Weak caller: ", Demo\Calculator::sum('40', 2), PHP_EOL;

foreach ([new ReflectionFunction('add'), new ReflectionClass(Demo\Calculator::class)] as $symbol) {
    printf("%s in %s:%d-%d\n", $symbol->getName(), $symbol->getFileName(),
        $symbol->getStartLine(), $symbol->getEndLine());
}

try {
    add('40', 2);
} catch (TypeError $error) {
    echo "Strict caller: ", $error->getMessage(), PHP_EOL;
}

foreach (['Invalid input' => 'forty', 'Overflow' => PHP_INT_MAX] as $case => $value) {
    try {
        Demo\Calculator::sum($value, 1);
    } catch (TypeError $error) {
        printf("%s: %s in %s:%d\n%s\n", $case, $error->getMessage(),
            $error->getFile(), $error->getLine(), $error->getTraceAsString());
    }
}

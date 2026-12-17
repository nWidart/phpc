<?php
declare(strict_types=1);

function add(int $a, int $b): int
{
    return $a + $b;
}

function multiply(int $a, int $b): int
{
    return $a * $b;
}

function dispatch(string $function, int $a, int $b): int
{
    return $function($a, $b);
}

echo "Direct call: ", add(40, 2), PHP_EOL;
echo "Dynamic call: ", dispatch($argv[1] ?? 'multiply', 6, 7), PHP_EOL;
try {
    add(PHP_INT_MAX, 1);
} catch (TypeError $error) {
    echo "Zend handled overflow: ", $error->getMessage(), PHP_EOL;
}

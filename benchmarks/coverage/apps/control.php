<?php
declare(strict_types=1);

require __DIR__.'/vendor/autoload.php';

// Exercise a tiny entry and a guarded entry independently of package code.
function increment(int $value): int
{
    return $value + 1;
}

function doublePositive(int $value): int
{
    if ($value < 0) {
        return 0;
    }
    return $value * 2;
}

if (increment(2) !== 3 || doublePositive(4) !== 8) {
    throw new RuntimeException('Unexpected arithmetic result');
}
try {
    doublePositive(PHP_INT_MAX);
    throw new RuntimeException('Expected an overflow return type error');
} catch (TypeError $error) {
    echo $error->getMessage(), "\n";
}

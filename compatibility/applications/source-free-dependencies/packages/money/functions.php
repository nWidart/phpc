<?php

declare(strict_types=1);

namespace Acme\Money;

// Eager Composer file: loaded by the autoloader before any class.
function currencies(): array
{
    static $table = null;
    return $table ??= json_decode(
        file_get_contents(__DIR__ . '/data/currencies.json'),
        true,
        flags: JSON_THROW_ON_ERROR,
    );
}

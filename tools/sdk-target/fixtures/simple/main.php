<?php
declare(strict_types=1);

function add(int $a, int $b): int {
    return $a + $b;
}

echo json_encode([add(40, 2), PHP_VERSION, PHP_ZTS, PHP_DEBUG, get_loaded_extensions()]);

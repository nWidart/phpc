<?php
declare(strict_types=1);

require __DIR__ . '/vendor/autoload.php';

$total = (new Example\Receipt())->total();
echo json_encode([$total, PHP_VERSION, PHP_ZTS, PHP_DEBUG, get_loaded_extensions()]);

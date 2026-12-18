<?php

declare(strict_types=1);

function seats(int $rows, int $width): int
{
    return $rows * $width;
}

$hall = parse_ini_file(__DIR__.'/hall.ini');
if (($argv[1] ?? '') !== $hall['code']) {
    fwrite(STDERR, "unknown hall\n");
    exit(4);
}

$count = seats((int) $hall['rows'], (int) $hall['width']);
require __DIR__.'/notice.php';

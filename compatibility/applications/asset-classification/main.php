<?php

declare(strict_types=1);

if ((require __DIR__.'/lang/answer.php') !== 42) {
    exit(3);
}
if (($argv[2] ?? '') === '--sealed') {
    foreach ([__FILE__, __DIR__.'/lang/answer.php'] as $module) {
        if (!is_file($module) || @file_get_contents($module) !== false) {
            exit(4);
        }
    }
}

$bytes = file_get_contents(__DIR__.'/lang/'.$argv[1]);
if ($bytes === false) {
    exit(5);
}
echo $bytes;

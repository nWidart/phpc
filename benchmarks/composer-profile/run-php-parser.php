<?php
declare(strict_types=1);


require __DIR__.'/php-parser.php';

function workload(string $input): string
{
    return implode(', ', publicActions($input))."\n";
}

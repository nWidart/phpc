<?php

declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;

define('LARAVEL_START', microtime(true));

$format = $argv[1] ?? 'json';
$count = filter_var($argv[2] ?? 1, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
if ($argc > 3 || !in_array($format, ['json', 'blade'], true) || !$count) {
    fwrite(STDERR, "Usage: request.php [json|blade] [positive-count]\n");
    exit(2);
}

require __DIR__.'/vendor/autoload.php';
$app = require __DIR__.'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$accept = $format === 'json' ? 'application/json' : 'text/html';

for ($i = 0; $i < $count; ++$i) {
    $request = Request::create('/quote', 'GET', server: ['HTTP_ACCEPT' => $accept]);
    $response = $kernel->handle($request);
    $kernel->terminate($request, $response);
    if (!$response->isOk()) {
        fwrite(STDERR, "GET /quote failed with HTTP ".$response->getStatusCode()."\n");
        exit(1);
    }
}

echo rtrim($response->getContent()), "\n";

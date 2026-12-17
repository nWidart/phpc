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

// The first request boots the application and primes framework caches.
$measure = getenv('PHPC_BENCH') === '1' && $count > 1;
for ($i = 0; $i < $count; ++$i) {
    if ($measure && $i === 1) {
        $started = hrtime(true);
    }
    $request = Request::create('/quote', 'GET', server: ['HTTP_ACCEPT' => $accept]);
    $response = $kernel->handle($request);
    $kernel->terminate($request, $response);
    // This fixture reuses the array store. Drop in-memory attributes after
    // save so a new client cannot inherit the last request's CSRF token.
    if ($request->hasSession()) {
        $request->session()->flush();
    }
    if (!$response->isOk()) {
        fwrite(STDERR, "GET /quote failed with HTTP ".$response->getStatusCode()."\n");
        exit(1);
    }
}

if ($measure) {
    fwrite(STDERR, (hrtime(true) - $started)."\n");
}
echo rtrim($response->getContent()), "\n";

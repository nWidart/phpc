<?php
// A real early return in Laravel's fourth global middleware. Time the entire
// kernel lifecycle including request creation and termination.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$count = (int) $argv[2];
$warmup = (int) $argv[3];
$server = ['HTTP_ORIGIN' => 'https://example.test', 'HTTP_ACCESS_CONTROL_REQUEST_METHOD' => 'GET'];
$expected = ['Access-Control-Allow-Origin' => '*', 'Access-Control-Allow-Methods' => 'GET',
    'Vary' => 'Access-Control-Request-Method, Access-Control-Request-Headers'];

$elapsed = 0;
for ($i = -$warmup; $i < $count; ++$i) {
    $start = hrtime(true);
    $request = Request::create('/api/quote', 'OPTIONS', server: $server);
    $response = $kernel->handle($request);
    $kernel->terminate($request, $response);
    $duration = hrtime(true) - $start;
    if ($response->getStatusCode() !== 204 || $response->getContent() !== ''
        || $request->route() !== null || $request->hasSession() || $response->headers->getCookies()) {
        throw new RuntimeException("Unexpected preflight response at iteration $i");
    }
    foreach ($expected as $name => $value) {
        if ($response->headers->get($name) !== $value) {
            throw new RuntimeException("Unexpected $name at iteration $i");
        }
    }
    if ($i >= 0) {
        $elapsed += $duration;
    }
}
echo json_encode([
    'elapsed_ns' => $elapsed, 'headers' => $expected, 'status' => $response->getStatusCode(),
    'laravel' => $app->version(), 'php' => PHP_VERSION,
], JSON_THROW_ON_ERROR), PHP_EOL;

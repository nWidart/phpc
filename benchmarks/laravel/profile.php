<?php
// Match the fixture lifecycle. Do not mix this diagnostic run with throughput.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$count = (int) $argv[2];
$mode = $argv[3] ?? 'full';
if (!in_array($mode, ['full', 'no-web', 'no-global', 'route-only'], true)) {
    throw new InvalidArgumentException($mode);
}
$times = ['create' => 0, 'handle' => 0, 'terminate' => 0];

for ($i = 0; $i <= $count; ++$i) {
    $start = hrtime(true);
    $request = Request::create('/quote', 'GET', server: ['HTTP_ACCEPT' => 'application/json']);
    $created = hrtime(true);
    $response = $kernel->handle($request);
    $handled = hrtime(true);
    $kernel->terminate($request, $response);
    // This fixture reuses the array store. Drop in-memory attributes after
    // save so a new client cannot inherit the last request's CSRF token.
    if ($request->hasSession()) {
        $request->session()->flush();
    }
    $end = hrtime(true);
    if (!$response->isOk() || $response->getContent() !== '{"currency":"EUR","total":3699}') {
        throw new RuntimeException("Unexpected response at request $i");
    }
    if ($i === 0 && isset($argv[3])) {
        // Diagnostic controls only. Change the group's contents after
        // Laravel boot and before the first timed request.
        if ($mode === 'no-web' || $mode === 'route-only') {
            $groups = $kernel->getMiddlewareGroups();
            $groups['web'] = [];
            $kernel->setMiddlewareGroups($groups);
        }
        if ($mode === 'no-global' || $mode === 'route-only') {
            $kernel->setGlobalMiddleware([]);
        }
    }
    if ($i > 0) {
        $times['create'] += $created - $start;
        $times['handle'] += $handled - $created;
        $times['terminate'] += $end - $handled;
    }
}
if (isset($argv[3])) {
    $times['global'] = $kernel->getGlobalMiddleware();
    $times['route'] = $app['router']->gatherRouteMiddleware($request->route());
}
echo json_encode($times, JSON_THROW_ON_ERROR), PHP_EOL;

<?php
// Diagnostic only. Bind to the actual protected method without subclassing it.
declare(strict_types=1);

use App\Http\Controllers\QuoteController;
use App\Services\Pricing;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Routing\ControllerDispatcher;

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$request = Request::create('/quote', server: ['HTTP_ACCEPT' => 'application/json']);
$kernel = $app->make(Kernel::class);
$response = $kernel->handle($request);
$kernel->terminate($request, $response);
if (!$response->isOk() || $response->getContent() !== '{"currency":"EUR","total":3699}') {
    throw new RuntimeException('Unexpected warmup response');
}
$route = $request->route();
$controller = $route->getController();
$dispatcher = new ControllerDispatcher($app);
$resolve = (new ReflectionMethod($dispatcher, 'resolveParameters'))->getClosure($dispatcher);
$count = (int) $argv[2];
$start = hrtime(true);
for ($i = 0; $i < $count; ++$i) {
    $args = $resolve($route, $controller, '__invoke');
}
$elapsed = hrtime(true) - $start;
if (!$controller instanceof QuoteController || count($args) !== 2 ||
    $args[0] !== $request || !$args[1] instanceof Pricing) {
    throw new RuntimeException('Unexpected arguments');
}
echo $elapsed, "\n";

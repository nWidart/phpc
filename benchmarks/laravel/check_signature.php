<?php
// Supply a different signature under the name in the compiled plan.
// Neither dispatch should inject the optional pricing argument.
declare(strict_types=1);

namespace App\Http\Controllers;

use App\Services\Pricing;
use Illuminate\Foundation\Application;
use Illuminate\Http\Request;
use Illuminate\Routing\ControllerDispatcher;
use Illuminate\Routing\Route;

final class QuoteController
{
    public function __invoke(Request $request, ?Pricing $pricing = null): string
    {
        if ($pricing !== null) {
            throw new \RuntimeException('Stale plan supplied the optional argument');
        }
        return $request->path();
    }
}

require $argv[1].'/vendor/autoload.php';
$app = new Application();
$app->instance('request', Request::create('/quote'));
$dispatcher = new ControllerDispatcher($app);
$route = new Route(['GET'], 'quote', QuoteController::class);
$route->parameters = [];
class_exists(Pricing::class);
foreach ([1, 2] as $i) {
    echo $dispatcher->dispatch($route, new QuoteController(), '__invoke'), "\n";
}

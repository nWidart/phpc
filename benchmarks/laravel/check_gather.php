<?php
// Compare stdout under stock and staged Laravel with separate private state.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Routing\Attributes\Controllers\Middleware;
use Illuminate\Routing\Attributes\Controllers\WithoutMiddleware;
use Illuminate\Routing\Router;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_gather.php APP_ROOT\n");
    exit(2);
}

function check(string $case, array $actual, array $expected): void {
    if ($actual !== $expected) {
        throw new AssertionError("$case expected ".json_encode($expected).", got ".json_encode($actual));
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR), "\n";
}

class Step {
    public static array $events = [];

    public function handle($request, $next) {
        self::$events[] = static::class;
        return $next($request);
    }

    public function terminate($request, $response) {
        self::$events[] = static::class;
    }
}

interface FirstRank {}
interface MiddleRank {}
interface LastRank {}
class FirstBase extends Step {}
class MiddleBase extends Step {}
class LastBase extends Step {}
class NearBase extends LastBase {}
final class FirstStep extends FirstBase implements FirstRank {}
final class MiddleStep extends MiddleBase implements MiddleRank {}
final class LastStep extends LastBase implements LastRank {}
final class CombinedStep extends NearBase implements LastRank, FirstRank {}
final class Lead extends Step {}
final class Gap extends Step {}
final class Space extends Step {}
final class Tail extends Step {}

// Use Laravel's unmodified sorter as the oracle, including equal interface
// priorities and unranked gaps. All seven names are already loaded.
function checkPermutations(Router $router): void {
    $router->middlewarePriority = ['FirstRank', 'MiddleBase', 'LastRank', 'Lead'];
    $count = 0;
    $visit = static function ($prefix, $rest) use (&$visit, &$count, $router) {
        if (!$rest) {
            $expected = (new Illuminate\Routing\SortedMiddleware($router->middlewarePriority, $prefix))->all();
            if ($router->resolveMiddleware($prefix) !== $expected) {
                throw new AssertionError('order mismatch for '.implode(',', $prefix));
            }
            ++$count;
            return;
        }
        foreach ($rest as $i => $name) {
            $tail = $rest;
            unset($tail[$i]);
            $visit([...$prefix, $name], $tail);
        }
    };
    $visit([], ['Lead', 'FirstStep', 'MiddleStep', 'LastStep', 'CombinedStep', 'Gap', 'Space']);
    check('priority permutations', [$count], [5040]);
}

function checkOrder(Router $router): void {
    $route = $router->get('/order', fn () => 'ok')->middleware([
        'Lead', 'LastStep', 'Gap', 'MiddleStep', 'Space', 'FirstStep', 'Tail',
    ]);
    $gather = fn () => $router->gatherRouteMiddleware($route);

    // Laravel moves one inversion at a time, inserting before the previous
    // ranked item. Unranked entries do not necessarily keep their indices.
    $router->middlewarePriority = ['FirstRank', 'MiddleRank', 'LastRank'];
    foreach (['cold', 'warm'] as $case) {
        check("interfaces $case", $gather(), ['Lead', 'FirstStep', 'MiddleStep', 'LastStep', 'Gap', 'Space', 'Tail']);
    }
    $router->middlewarePriority = ['MiddleBase', 'FirstBase', 'LastBase'];
    check('parents', $gather(), ['Lead', 'MiddleStep', 'FirstStep', 'LastStep', 'Gap', 'Space', 'Tail']);
    $router->middlewarePriority = ['FirstBase', 'LastBase', 'MiddleBase'];
    check('cross two ranks', $gather(), ['Lead', 'FirstStep', 'LastStep', 'Gap', 'MiddleStep', 'Space', 'Tail']);

    // The first matching name wins even when it comes later in the map.
    $router->middlewarePriority = ['LastBase', 'LastRank', 'MiddleStep', 'LastStep'];
    check('exact before interface', $gather(), ['Lead', 'MiddleStep', 'LastStep', 'Gap', 'Space', 'FirstStep', 'Tail']);
    $router->middlewarePriority = ['LastBase', 'MiddleStep', 'LastRank'];
    check('interface before parent', $gather(), ['Lead', 'MiddleStep', 'LastStep', 'Gap', 'Space', 'FirstStep', 'Tail']);
    $router->middlewarePriority = ['LastBase', 'MiddleStep'];
    check('parent alone', $gather(), ['Lead', 'LastStep', 'Gap', 'MiddleStep', 'Space', 'FirstStep', 'Tail']);

    $combined = $router->get('/combined', fn () => 'ok')->middleware(['CombinedStep', 'Gap', 'MiddleStep']);
    $router->middlewarePriority = ['FirstRank', 'MiddleStep', 'LastRank'];
    check('first declared interface', $router->gatherRouteMiddleware($combined), ['MiddleStep', 'CombinedStep', 'Gap']);
    $router->middlewarePriority = ['LastBase', 'MiddleStep', 'NearBase'];
    check('nearest parent', $router->gatherRouteMiddleware($combined), ['MiddleStep', 'CombinedStep', 'Gap']);
    $router->middlewarePriority = ['MiddleStep', 'LastBase'];
    check('grandparent', $router->gatherRouteMiddleware($combined), ['MiddleStep', 'CombinedStep', 'Gap']);
}

#[WithoutMiddleware('FirstBase', only: ['show'])]
#[WithoutMiddleware('Gap', except: ['show'])]
final class ProbeController {
    #[Middleware('Tail')]
    #[WithoutMiddleware('omit')]
    public function show() {}

    public function other() {}
}

class BasicController {
    public function show() {}
    #[WithoutMiddleware('Gap')]
    public function filtered() {}
}

#[WithoutMiddleware('FirstBase')]
class ExcludingController extends BasicController {}
final class ChildController extends ExcludingController {}

function checkExclusions(Router $router): void {
    $router->middlewarePriority = ['FirstRank', 'MiddleRank', 'LastRank'];
    $router->aliasMiddleware('omit', LastStep::class);
    $stack = ['LastStep', 'Gap', 'FirstStep', 'MiddleStep'];
    $plain = $router->get('/plain', [BasicController::class, 'show'])->middleware($stack);
    $filtered = $router->get('/filtered', [BasicController::class, 'filtered'])->middleware($stack);
    $child = $router->get('/child', [ChildController::class, 'show'])->middleware($stack);
    check('plain controller', $router->gatherRouteMiddleware($plain), ['FirstStep', 'MiddleStep', 'LastStep', 'Gap']);
    $plain->withoutMiddleware('Gap');
    check('live exclusion', $router->gatherRouteMiddleware($plain), ['FirstStep', 'MiddleStep', 'LastStep']);
    check('method exclusion', $router->gatherRouteMiddleware($filtered), ['FirstStep', 'MiddleStep', 'LastStep']);
    check('parent exclusion', $router->gatherRouteMiddleware($child), ['MiddleStep', 'LastStep', 'Gap']);
    $route = $router->get('/show', [ProbeController::class, 'show'])->middleware($stack);
    $other = $router->get('/other', [ProbeController::class, 'other'])->middleware($stack);
    $gather = fn () => $router->gatherRouteMiddleware($route);
    check('controller exclusions', $gather(), ['Gap', 'MiddleStep', 'Tail']);
    check('other method', $router->gatherRouteMiddleware($other), ['FirstStep', 'MiddleStep', 'LastStep']);
    $router->aliasMiddleware('omit', MiddleStep::class);
    check('changed excluded alias', $gather(), ['LastStep', 'Gap', 'Tail']);
    $route->withoutMiddleware('Gap');
    check('added route exclusion', $gather(), ['LastStep', 'Tail']);
}

function checkAutoload(Router $router): void {
    $loads = [];
    $loader = function (string $name) use (&$loads) {
        if (in_array($name, ['MissingStep', 'LazyStep', 'NamedStep'], true)) {
            $loads[] = $name;
        }
        if ($name === 'LazyStep') {
            class_alias(FirstStep::class, $name);
        }
    };
    spl_autoload_register($loader, true, true);
    try {
        $router->middlewarePriority = ['FirstRank', 'LastRank', 'NamedStep'];
        $router->aliasMiddleware('again', LastStep::class);
        $router->middlewareGroup('repeated', ['LastStep', 'Gap', 'LazyStep', 'again']);
        $route = $router->get('/lazy', fn () => 'ok')->middleware(['repeated', 'LazyStep', 'LastStep']);
        foreach (['cold', 'warm'] as $case) {
            check("duplicates $case", $router->gatherRouteMiddleware($route), ['LazyStep', 'LastStep', 'Gap']);
            check("autoload $case", $loads, $case === 'cold' ? ['LazyStep'] : []);
            $loads = [];
        }

        // Exact matches need no lookup. Each unresolved occurrence gets both
        // class_implements and class_parents before the final deduplication.
        $router->middlewareGroup('unknown', ['NamedStep', 'MissingStep', 'MissingStep']);
        $unknown = $router->get('/unknown', fn () => 'ok')->middleware('unknown');
        check('unknown names', $router->gatherRouteMiddleware($unknown), ['NamedStep', 'MissingStep']);
        check('unknown lookups', $loads, ['MissingStep', 'MissingStep', 'MissingStep', 'MissingStep']);
        $loads = [];
        class_alias(FirstStep::class, 'MissingStep');
        check('late class', $router->gatherRouteMiddleware($unknown), ['MissingStep', 'NamedStep']);
        check('late lookups', $loads, []);
    } finally {
        spl_autoload_unregister($loader);
    }
}

function checkLive(Kernel $kernel, Router $router): void {
    $kernel->setGlobalMiddleware([]);
    $router->aliasMiddleware('pick', FirstStep::class);
    $router->middlewareGroup('live', ['pick', 'Gap', 'LastStep']);
    $router->middlewarePriority = ['FirstStep', 'MiddleStep', 'LastStep'];
    $route = $router->get('/live', fn () => 'ok')->middleware('live');

    // Keep the same route. Termination must be the first gather after each
    // change, and the next dispatch must observe the same updated stack.
    $run = function (string $case, array $before, Closure $change, array $after) use ($kernel) {
        Step::$events = [];
        $request = Request::create('/live');
        $response = $kernel->handle($request);
        if ($response->getStatusCode() !== 200 || $response->getContent() !== 'ok') {
            throw new AssertionError("$case dispatch failed");
        }
        check("$case handle", Step::$events, $before);
        Step::$events = [];
        $change();
        $kernel->terminate($request, $response);
        check("$case terminate", Step::$events, $after);
    };

    $initial = ['FirstStep', 'Gap', 'LastStep'];
    $alias = ['MiddleStep', 'Gap', 'LastStep'];
    $group = ['MiddleStep', 'LastStep', 'Space'];
    $priority = ['LastStep', 'Space', 'MiddleStep'];
    $run('alias', $initial, fn () => $router->aliasMiddleware('pick', MiddleStep::class), $alias);
    $run('group', $alias, fn () => $router->middlewareGroup('live', ['LastStep', 'Space', 'pick']), $group);
    $run('priority', $group, fn () => $router->middlewarePriority = ['LastBase', 'MiddleBase'], $priority);
    $run('exclude', $priority, fn () => $route->withoutMiddleware('pick'), ['LastStep', 'Space']);
}

try {
    define('LARAVEL_START', microtime(true));
    require $argv[1].'/vendor/autoload.php';
    $app = require $argv[1].'/bootstrap/app.php';
    $kernel = $app->make(Kernel::class);
    $app->instance('request', Request::create('/'));
    $kernel->bootstrap();
    $router = $app['router'];
    checkOrder($router);
    checkPermutations($router);
    checkExclusions($router);
    checkAutoload($router);
    checkLive($kernel, $router);
} catch (Throwable $error) {
    $detail = $error instanceof AssertionError && $error->getFile() === __FILE__
        ? $error->getMessage() : $error::class.' at '.basename($error->getFile()).':'.$error->getLine();
    fwrite(STDERR, $detail."\n");
    exit(1);
}

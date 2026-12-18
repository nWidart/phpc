<?php
// Compare stdout under stock and reusable Laravel with separate private state.
declare(strict_types=1);

use Illuminate\Container\Attributes\Scoped;
use Illuminate\Container\Attributes\Singleton;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Events\Terminating;
use Illuminate\Http\Request;
use Illuminate\Http\Response;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_factories.php APP_ROOT\n");
    exit(2);
}

function check(bool $ok, string $case): void
{
    if (!$ok) {
        fwrite(STDERR, "Factory check failed at $case\n");
        exit(1);
    }
}

interface ObservedMiddleware {}

class PlainMiddleware implements ObservedMiddleware
{
    public static array $events = [];
    public array $state = [];
    public int $handled = 0;

    public function handle($request, $next)
    {
        self::$events[] = static::class.' handle '.(++$this->handled);
        return $next($request);
    }

    public function terminate($request, $response): void
    {
        self::$events[] = static::class.' terminate '.$this->handled;
    }
}

final class RouteLayer extends PlainMiddleware {}
final class OuterLayer extends PlainMiddleware {}

#[Singleton]
final class SharedLayer extends PlainMiddleware {}

#[Scoped]
final class ScopedLayer extends PlainMiddleware {}

function checkKernel(Application $app): void
{
    $app->instance('request', Request::create('/'));
    $kernel = $app->make(Kernel::class);
    $kernel->bootstrap();
    $kernel->setGlobalMiddleware([OuterLayer::class]);
    $app['router']->get('/factories', fn () => new Response('ok', 202))->middleware(RouteLayer::class);
    $app['events']->listen(Terminating::class, fn () => PlainMiddleware::$events[] = 'terminating');
    $app->terminating(fn () => PlainMiddleware::$events[] = 'done');

    foreach (['cold', 'warm', 'late'] as $case) {
        PlainMiddleware::$events = [];
        $request = Request::create('/factories');
        $response = $kernel->handle($request);
        check($response->getStatusCode() === 202 && $response->getContent() === 'ok', "$case dispatch");
        $expected = ['OuterLayer handle 1', 'RouteLayer handle 1', 'terminating'];
        // The first resolution to see the new callback must be termination.
        if ($case === 'late') {
            $app->afterResolving(RouteLayer::class, fn () => PlainMiddleware::$events[] = 'after route');
            $expected[] = 'after route';
        }
        $kernel->terminate($request, $response);
        $events = PlainMiddleware::$events;
        check($events === [...$expected, 'RouteLayer terminate 0', 'OuterLayer terminate 0', 'done'],
            "$case termination order or state");
        echo $case, ' ', implode(', ', $events), "\n";
    }
}

function warmed(): Application
{
    $app = new Application();
    $seen = [];
    for ($i = 0; $i < 4; ++$i) {
        $layer = $app->make(RouteLayer::class);
        check($layer::class === RouteLayer::class && !in_array($layer, $seen, true), "fresh identity $i");
        check($layer->state === [] && $layer->handled === 0, "default state $i");
        check($app->resolved(RouteLayer::class) && !$app->bound(RouteLayer::class), "resolution flags $i");
        $layer->state[] = $i;
        ++$layer->handled;
        $seen[] = $layer;
    }
    return $app;
}

function checkCallbacks(): void
{
    // Test each guard alone. An exact callback could mask a missed interface match.
    foreach (['resolving', 'afterResolving'] as $phase) {
        foreach ([ObservedMiddleware::class, PlainMiddleware::class, RouteLayer::class, 'global'] as $type) {
            $app = warmed();
            $case = "$phase $type";
            $callback = static function ($layer, $container) use ($app, $case) {
                check($container === $app && $layer::class === RouteLayer::class, "$case arguments");
                $layer->state[] = $case;
            };
            if ($type === 'global') {
                $app->$phase($callback);
            } else {
                $app->$phase($type, $callback);
            }
            for ($i = 0; $i < 2; ++$i) {
                check($app->make(RouteLayer::class)->state === [$case], "$case call $i");
            }
            echo $case, "\n";
        }
    }

    $app = warmed();
    $app->resolving('LateInterface', fn ($layer) => $layer->state[] = 'resolve');
    $app->afterResolving('LateInterface', fn ($layer) => $layer->state[] = 'after');
    check($app->make(RouteLayer::class)->state === [], 'unmatched callback');
    class_alias(ObservedMiddleware::class, 'LateInterface');
    check($app->make(RouteLayer::class)->state === ['resolve', 'after'], 'new interface alias');
    echo "late interface resolve, after\n";

    foreach (['global', ObservedMiddleware::class] as $type) {
        $app = warmed();
        $calls = [];
        $before = static function ($abstract, $parameters, $container) use ($app, &$calls) {
            check($container === $app && $abstract === RouteLayer::class, 'before arguments');
            $calls[] = $parameters;
            if ($parameters === []) {
                $container->instance($abstract, new OuterLayer());
            }
        };
        if ($type === 'global') {
            $app->beforeResolving($before);
        } else {
            $app->beforeResolving($type, $before);
        }
        check($app->make(RouteLayer::class) instanceof OuterLayer, "before $type same-call replacement");
        check($app->make(RouteLayer::class, ['flag' => 42]) instanceof RouteLayer, "before $type override");
        check($calls === [[], ['flag' => 42]], "before $type");
        echo "before $type with and without parameters\n";
    }
}

function checkChanges(): void
{
    // A parameterized build alone must not mark the class resolved in a new app.
    $app = new Application();
    $parameterized = $app->make(RouteLayer::class, ['flag' => 42]);
    check($parameterized instanceof RouteLayer && !$app->resolved(RouteLayer::class), 'parameterized build');
    check($app->make(RouteLayer::class) !== $parameterized && $app->resolved(RouteLayer::class), 'plain build');

    $app = warmed();
    $instance = new RouteLayer();
    $app->instance(RouteLayer::class, $instance);
    check($app->make(RouteLayer::class) === $instance, 'instance');
    check($app->make(RouteLayer::class, ['flag' => 42]) !== $instance, 'override bypasses instance');
    check($app->make(RouteLayer::class) === $instance, 'override preserves instance');

    $app->bind(RouteLayer::class, static function ($container, $parameters) {
        $layer = new OuterLayer();
        $layer->state = $parameters;
        return $layer;
    });
    check($app->make(RouteLayer::class) instanceof OuterLayer, 'binding replaces instance');
    check($app->make(RouteLayer::class, ['flag' => 42])->state === ['flag' => 42], 'factory parameters');
    check($app->make(RouteLayer::class)->state === [], 'override cleared');

    $app = warmed();
    $app->alias(OuterLayer::class, RouteLayer::class);
    check($app->make(RouteLayer::class) instanceof OuterLayer, 'alias replaces warmed class');

    $app = warmed();
    $app->extend(RouteLayer::class, static function (RouteLayer $layer) {
        check($layer->state === [], 'extender input');
        return new OuterLayer();
    });
    $app->extend(RouteLayer::class, static function (OuterLayer $layer) {
        $layer->state[] = 'extended';
        return $layer;
    });
    $first = $app->make(RouteLayer::class);
    $second = $app->make(RouteLayer::class);
    check($first !== $second && $first->state === ['extended'] && $second->state === ['extended'], 'extenders');
    $app->forgetExtenders(RouteLayer::class);
    check($app->make(RouteLayer::class) instanceof RouteLayer, 'removed extenders');
    echo "instance, binding, overrides, alias, extenders\n";
}

function checkSharing(): void
{
    $app = warmed();
    $app->singleton(RouteLayer::class);
    $app->make(OuterLayer::class);
    $app->make(OuterLayer::class);
    $app->scoped(OuterLayer::class);
    $instances = [];
    foreach ([RouteLayer::class, OuterLayer::class, SharedLayer::class, ScopedLayer::class] as $type) {
        $instances[$type] = $app->make($type);
        check($app->make($type) === $instances[$type], "$type shared");
    }
    $app->forgetScopedInstances();
    foreach ($instances as $type => $previous) {
        $current = $app->make($type);
        $scoped = $type === OuterLayer::class || $type === ScopedLayer::class;
        check(($current !== $previous) === $scoped && $app->make($type) === $current, "$type scope reset");
    }
    echo "singleton and scoped bindings and attributes\n";
}

try {
    define('LARAVEL_START', microtime(true));
    require $argv[1].'/vendor/autoload.php';
    $app = require $argv[1].'/bootstrap/app.php';
    checkKernel($app);
    checkCallbacks();
    checkChanges();
    checkSharing();
} catch (Throwable $error) {
    // Keep exception arguments and environment values out of the transcript.
    fwrite(STDERR, $error::class.' at '.basename($error->getFile()).':'.$error->getLine()."\n");
    exit(1);
}

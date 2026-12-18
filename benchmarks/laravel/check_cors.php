<?php
// Compare stdout under stock and reusable Laravel with separate private state.
declare(strict_types=1);

use Fruitcake\Cors\CorsService;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Foundation\Application;
use Illuminate\Http\Middleware\HandleCors;
use Illuminate\Http\Request;
use Illuminate\Http\Response;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_cors.php APP_ROOT\n");
    exit(2);
}

function check(bool $ok, string $case): void
{
    if (!$ok) {
        fwrite(STDERR, "CORS check failed at $case\n");
        exit(1);
    }
}

function service(HandleCors $layer): CorsService
{
    return (new ReflectionProperty(HandleCors::class, 'cors'))->getValue($layer);
}

function warmed(): Application
{
    $app = new Application();
    $container = new ReflectionProperty(HandleCors::class, 'container');
    $layers = $services = [];
    $request = Request::create('/', 'GET', [], [], [], ['HTTP_ORIGIN' => 'https://old.test']);
    for ($i = 0; $i < 4; ++$i) {
        $layer = $app->make(HandleCors::class);
        $cors = service($layer);
        check($layer::class === HandleCors::class && !in_array($layer, $layers, true), "middleware identity $i");
        check($container->getValue($layer) === $app, "container identity $i");
        check($cors::class === CorsService::class && !in_array($cors, $services, true), "service identity $i");
        foreach ([HandleCors::class, CorsService::class] as $class) {
            check($app->resolved($class) && !$app->bound($class), "$class transient $i");
        }
        check(!$cors->isOriginAllowed($request), "default options $i");
        $cors->setOptions(['allowed_origins' => ['https://old.test']]);
        check($cors->isOriginAllowed($request), "mutable options $i");
        $layers[] = $layer;
        $services[] = $cors;
    }
    return $app;
}

function checkBindings(): void
{
    $app = warmed();
    $made = [];
    $factory = static function ($container, $parameters) use ($app, &$made) {
        check($container === $app && $parameters === [], 'factory arguments');
        return $made[] = new CorsService();
    };
    $app->bind(CorsService::class, $factory);
    $first = $app->make(HandleCors::class);
    $second = $app->make(HandleCors::class);
    check($made === [service($first), service($second)] && $made[0] !== $made[1], 'transient factory');

    $app->singleton(CorsService::class, $factory);
    $third = $app->make(HandleCors::class);
    $fourth = $app->make(HandleCors::class);
    check($third !== $fourth && count($made) === 3 && service($third) === $made[2]
        && service($fourth) === $made[2] && service($first) === $made[0], 'singleton rebind');
    $app->bind(CorsService::class, $factory);
    $next = service($app->make(HandleCors::class));
    check(count($made) === 4 && $next === $made[3], 'replace singleton');

    $app = warmed();
    $replacement = new CorsService();
    $inputs = [];
    $app->extend(CorsService::class, static function (CorsService $service, $container) use ($app, &$inputs, $replacement) {
        check($container === $app, 'extender container');
        $inputs[] = $service;
        return $replacement;
    });
    for ($i = 0; $i < 2; ++$i) {
        check(service($app->make(HandleCors::class)) === $replacement, "extender result $i");
    }
    check(count($inputs) === 2 && $inputs[0] !== $inputs[1], 'extender inputs');
    $app->forgetExtenders(CorsService::class);
    check(service($app->make(HandleCors::class)) !== $replacement && count($inputs) === 2, 'extender removed');
    echo "fresh middleware and service, factory, singleton, rebind, extender\n";
}

function checkHooks(): void
{
    // Install each hook alone so a fallback for one cannot mask a missed guard for another.
    foreach ([CorsService::class, HandleCors::class] as $class) {
        foreach (['beforeResolving', 'resolving', 'afterResolving'] as $phase) {
            $app = warmed();
            $events = [];
            $app->$phase($class, static function (...$args) use (&$events) {
                $events[] = $args;
            });
            $layer = $app->make(HandleCors::class);
            $object = $class === HandleCors::class ? $layer : service($layer);
            $expected = $phase === 'beforeResolving' ? [$class, [], $app] : [$object, $app];
            check($events === [$expected], "$phase $class arguments");
            echo $phase, ' ', $class, "\n";
        }
    }
}

function checkOptions(): void
{
    $app = warmed();
    $origin = 'https://override.test';
    $request = Request::create('/', 'GET', [], [], [], ['HTTP_ORIGIN' => $origin]);
    $options = ['allowed_origins' => [$origin]];
    $override = $app->makeWith(CorsService::class, ['options' => $options]);
    check($override->isOriginAllowed($request), 'makeWith options');
    check(!service($app->make(HandleCors::class))->isOriginAllowed($request), 'makeWith options leaked');

    // Observe the constructor before handle() can replace its options from config.
    $app->when(CorsService::class)->needs('$options')->give($options);
    check(service($app->make(HandleCors::class))->isOriginAllowed($request), 'contextual options');
    $empty = $app->makeWith(CorsService::class, ['options' => []]);
    check(!$empty->isOriginAllowed($request), 'explicit empty options');
    check(service($app->make(HandleCors::class))->isOriginAllowed($request), 'contextual options restored');
    echo "constructor options, explicit override, recovery\n";
}

function checkKernel(Application $app): void
{
    $app->instance('request', Request::create('/'));
    $kernel = $app->make(Kernel::class);
    $kernel->bootstrap();
    $kernel->setGlobalMiddleware([HandleCors::class]);
    $calls = 0;
    $app['router']->match(['GET', 'OPTIONS'], '/{group}/probe', static function () use (&$calls) {
        ++$calls;
        return new Response('route', 202, ['Vary' => 'Accept']);
    });

    $send = static function (string $case, string $url, string $method, string $origin, array $expected,
        string $vary, bool $intercept = false, ?Closure $beforeTerminate = null) use ($kernel, &$calls) {
        $server = ['HTTP_ORIGIN' => $origin];
        if ($method === 'preflight') {
            $method = 'OPTIONS';
            $server['HTTP_ACCESS_CONTROL_REQUEST_METHOD'] = 'GET';
            $server['HTTP_ACCESS_CONTROL_REQUEST_HEADERS'] = 'X-Probe';
        }
        $request = Request::create("https://$url", $method, [], [], [], $server);
        $before = $calls;
        $response = $kernel->handle($request);
        check($calls === $before + ($intercept ? 0 : 1), "$case route calls");
        check($response->getStatusCode() === ($intercept ? 204 : 202)
            && $response->getContent() === ($intercept ? '' : 'route'), "$case response");
        $headers = [];
        foreach ($response->headers->all() as $name => $values) {
            if (str_starts_with($name, 'access-control-')) {
                check(count($values) === 1, "$case duplicate header");
                $headers[substr($name, strlen('access-control-'))] = $values[0];
            }
        }
        ksort($headers);
        ksort($expected);
        check($headers === $expected, "$case CORS headers");
        check($response->headers->all('vary') === [$vary], "$case Vary");
        if ($beforeTerminate) {
            $beforeTerminate();
        }
        $kernel->terminate($request, $response);
        echo $case, ' ', $response->getStatusCode(), ' ', $vary, ' ',
            json_encode($headers, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES), "\n";
    };

    // Multiple origins force Fruitcake to check the request instead of sending a fixed origin.
    $old = 'https://one.test';
    $new = 'https://two.test';
    $api = 'api.test/v1/probe';
    $app['config']->set('cors', [
        'paths' => ['api.test' => ['/v1/*/'], 'public/*'],
        'allowed_origins' => [$old, 'https://other.test'],
        'allowed_methods' => ['get', 'post'],
        'allowed_headers' => ['X-Probe'],
        'supports_credentials' => true,
        'exposed_headers' => ['X-Result'],
        'max_age' => 60,
    ]);
    $allowed = ['allow-origin' => $old, 'allow-credentials' => 'true'];
    $actual = $allowed + ['expose-headers' => 'X-Result'];
    $preflight = $allowed + ['allow-methods' => 'GET, POST', 'allow-headers' => 'x-probe', 'max-age' => '60'];
    $vary = 'Origin, Access-Control-Request-Method';
    $send('allowed', $api, 'GET', $old, $actual, 'Accept, Origin');
    $send('allowed preflight', $api, 'preflight', $old, $preflight, $vary, true);
    $send('denied', $api, 'GET', $new, [], 'Accept, Origin');
    $send('denied preflight', $api, 'preflight', $new, [], $vary, true);
    $send('other host', 'web.test/v1/probe', 'preflight', $old, [], 'Accept');
    $send('host overrides fallback', 'api.test/public/probe', 'GET', $old, [], 'Accept');
    $send('fallback', 'web.test/public/probe', 'GET', $old, $actual, 'Accept, Origin');

    // setOptions retains omitted fields. A reused service would leak credentials, exposure and max age.
    $app['config']->set('cors', [
        'paths' => ['web.test' => ['v1/*']],
        'allowed_origins' => [$new, 'https://other.test'],
        'allowed_methods' => ['get'],
        'allowed_headers' => ['*'],
    ]);
    $web = 'web.test/v1/probe';
    $allowed = ['allow-origin' => $new];
    $preflight = $allowed + ['allow-methods' => 'GET', 'allow-headers' => 'X-Probe', 'max-age' => '0'];
    $vary = 'Origin, Access-Control-Request-Headers, Access-Control-Request-Method';
    $send('old host', $api, 'GET', $new, [], 'Accept');
    $send('old path', 'web.test/public/probe', 'GET', $new, [], 'Accept');
    $send('old origin', $web, 'GET', $old, [], 'Accept, Origin');
    $send('new origin', $web, 'GET', $new, $allowed, 'Accept, Origin');
    $send('plain OPTIONS', $web, 'OPTIONS', $new, $allowed, 'Accept, Access-Control-Request-Method, Origin');
    $send('new preflight', $web, 'preflight', $new, $preflight, $vary, true);

    HandleCors::skipWhen(static fn (Request $request) => $request->isMethod('OPTIONS'));
    try {
        $send('skipped', $web, 'preflight', $new, [], 'Accept');
        $send('not skipped', $web, 'GET', $new, $allowed, 'Accept, Origin');
    } finally {
        HandleCors::flushState();
    }
    // Termination must resolve the pair again, even after a preflight bypasses the route.
    $events = [];
    $send('recovered', $web, 'preflight', $new, $preflight, $vary, true, static function () use ($app, &$events) {
        foreach ([CorsService::class, HandleCors::class] as $class) {
            $app->afterResolving($class, static function ($object) use (&$events) {
                $events[] = $object;
            });
        }
    });
    check(count($events) === 2 && $events[1] instanceof HandleCors && service($events[1]) === $events[0],
        'late termination hooks');
    echo "termination hooks, service before middleware\n";
}

try {
    define('LARAVEL_START', microtime(true));
    require $argv[1].'/vendor/autoload.php';
    $app = require $argv[1].'/bootstrap/app.php';
    checkKernel($app);
    checkBindings();
    checkHooks();
    checkOptions();
} catch (Throwable $error) {
    // Keep exception arguments and environment values out of the transcript.
    fwrite(STDERR, $error::class.' at '.basename($error->getFile()).':'.$error->getLine()."\n");
    exit(1);
}

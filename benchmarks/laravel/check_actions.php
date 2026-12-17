<?php
// Run unchanged with the stock or staged autoloader and private Laravel state.
declare(strict_types=1);

use App\Http\Controllers\QuoteController;
use App\Services\Pricing;
use Illuminate\Container\Container;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Routing\ControllerDispatcher;

function check(string $case, mixed $actual, mixed $expected): void {
    if ($actual !== $expected) {
        throw new RuntimeException("$case expected ".var_export($expected, true).", got ".var_export($actual, true));
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR), "\n";
}

function quoteRequest(string $currency): Request {
    $request = Request::create('/quote', server: ['HTTP_ACCEPT' => 'application/json']);
    $request->attributes->set('currency', $currency);
    return $request;
}

try {
    define('LARAVEL_START', microtime(true));
    require $argv[1].'/vendor/autoload.php';
    $app = require $argv[1].'/bootstrap/app.php';
    $app->instance('request', $request = quoteRequest('EUR'));
    $app->make(Kernel::class)->bootstrap();
    $route = $app['router']->getRoutes()->match($request);
    $dispatcher = new ControllerDispatcher($app);
    $controller = new QuoteController();

    response(); // Building the response factory also resolves the request.
    $events = $seen = [];
    $app->beforeResolving(Request::class, function () use (&$events) {
        $events[] = 'request';
    });
    $app->beforeResolving(Pricing::class, function () use (&$events) {
        $events[] = 'pricing';
    });
    $app->resolving(Pricing::class, function (Pricing $pricing) use (&$events, &$seen) {
        if (in_array($pricing, $seen, true)) {
            throw new RuntimeException('Reused transient Pricing');
        }
        $seen[] = $pricing;
        $events[] = 'resolved';
    });
    $fail = false;
    $app->afterResolving(Pricing::class, function () use (&$events, &$fail) {
        $events[] = 'after';
        if ($fail) {
            throw new DomainException('pricing failed');
        }
    });

    $quote = function (string $case, array $params, array|string $result, array $expected)
        use ($dispatcher, $route, $controller, &$events) {
        $route->parameters = $params;
        $events = [];
        try {
            $actual = $dispatcher->dispatch($route, $controller, '__invoke')->getData(true);
        } catch (DomainException $error) {
            $actual = $error->getMessage();
        } catch (TypeError $error) {
            if (!str_contains($error->getMessage(), 'QuoteController::__invoke(): Argument #1 ($request)')
                || !str_contains($error->getMessage(), Pricing::class.' given')) {
                throw $error;
            }
            $actual = 'invalid request';
        }
        check($case, [$actual, $events], [$result, $expected]);
    };

    $eur = ['currency' => 'EUR', 'total' => 3699];
    $usd = ['currency' => 'USD', 'total' => 3699];
    $pricing = ['pricing', 'resolved', 'after'];
    $both = ['request', ...$pricing];
    check('pricing loaded', class_exists(Pricing::class, false), false);
    $quote('cold', [], $eur, $both);
    $quote('warm', [], $eur, $both);
    $app->instance('request', quoteRequest('USD'));
    $quote('new request', [], $usd, $both);
    $quote('route request', ['request' => $request], $eur, $pricing);
    $quote('route pricing', ['pricing' => new Pricing()], $usd, ['request']);
    $quote('route both', ['request' => $request, 'pricing' => new Pricing()], $eur, []);

    $app->bind(Pricing::class, function () use (&$events) {
        $events[] = 'factory';
        return new Pricing();
    });
    $bound = ['request', 'pricing', 'factory', 'resolved', 'after'];
    $quote('new binding', [], $usd, $bound);
    $fail = true;
    $quote('callback error', [], 'pricing failed', $bound);
    $fail = false;
    $quote('recovery', [], $usd, $bound);

    $events = [];
    $route->parameters = ['amount' => 101];
    check('scalar', [$dispatcher->dispatch($route, $controller, 'adjust'), $events], [200, []]);
    $route->parameters = [];
    $other = new class {
        public function __invoke(Request $request, ?Pricing $pricing = null, int $count = 7): array {
            return [$request->attributes->get('currency'), $pricing, $count];
        }
    };
    check('defaults', [$dispatcher->dispatch($route, $other, '__invoke'), $events], [['USD', null, 7], ['request']]);

    $custom = new class($app) extends ControllerDispatcher {
        protected function resolveClassMethodDependencies(array $parameters, $instance, $method) {
            return [quoteRequest('GBP'), new Pricing()];
        }
    };
    $events = [];
    $data = $custom->dispatch($route, $controller, '__invoke')->getData(true);
    check('dispatcher override', [$data, $events], [['currency' => 'GBP', 'total' => 3699], []]);

    $container = new class extends Container {
        public array $dependencies = [];
        public function fireAfterResolvingAttributeCallbacks(array $attributes, $object) {
            $this->dependencies[] = $object::class;
        }
    };
    $container->instance(Request::class, $request);
    $container->instance(Pricing::class, new Pricing());
    $data = (new ControllerDispatcher($container))->dispatch($route, $controller, '__invoke')->getData(true);
    check('container override', [$data, $container->dependencies], [$eur, [Request::class, Pricing::class]]);

    // Laravel sees Pricing already in the argument list, so it must skip the
    // factory even though the controller will reject the first argument.
    $app->instance(Request::class, new Pricing());
    $app->beforeResolving(Request::class, function () use (&$events) {
        $events[] = 'wrong request';
    });
    $quote('wrong type', [], 'invalid request', ['wrong request']);
} catch (Throwable $error) {
    fwrite(STDERR, $error."\n");
    exit(1);
}

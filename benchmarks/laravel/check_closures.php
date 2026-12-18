<?php
// Run unchanged with the stock or staged autoloader and private Laravel state.
declare(strict_types=1);

use App\Services\Pricing;
use Illuminate\Container\Attributes\Config;
use Illuminate\Container\Container;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Routing\CallableDispatcher;
use Illuminate\Routing\Route;

function check(string $case, mixed $actual, mixed $expected): void {
    if ($actual !== $expected) {
        throw new RuntimeException("$case expected ".var_export($expected, true).", got ".var_export($actual, true));
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR), "\n";
}

function dispatchRoute(CallableDispatcher $dispatcher, Route $route): mixed {
    return $dispatcher->dispatch($route, $route->getAction('uses'));
}

try {
    define('LARAVEL_START', microtime(true));
    require $argv[1].'/vendor/autoload.php';
    $app = require $argv[1].'/bootstrap/app.php';
    $app->instance('request', $original = Request::create('/first'));
    $app->make(Kernel::class)->bootstrap();
    $dispatcher = new CallableDispatcher($app);

    $events = $seen = [];
    $supplied = null;
    $optional = new Route('GET', 'probe/{id?}', function (Request $request, Pricing $pricing, ?string $id = null)
        use (&$supplied, &$seen) {
        if ($pricing !== $supplied) {
            if (in_array($pricing, $seen, true)) {
                throw new RuntimeException('Reused transient Pricing');
            }
            $seen[] = $pricing;
        }
        // Distinguish an inserted null from an omitted argument and keep extras visible.
        return [$request->path(), $pricing === $supplied, array_slice(func_get_args(), 2)];
    });
    $required = new Route('GET', 'required/{id}', function (Request $request, string $id) use (&$events) {
        $events[] = 'called';
        if ($id === 'fail') {
            throw new DomainException('action failed');
        }
        return [$request->path(), $id];
    });

    $probe = function (string $case, Route $route, array $params, array|string $result, array $expected)
        use ($dispatcher, &$events) {
        $route->parameters = $params;
        $events = [];
        try {
            $actual = dispatchRoute($dispatcher, $route);
        } catch (DomainException $error) {
            $actual = $error->getMessage();
        } catch (ArgumentCountError $error) {
            if (!str_contains($error->getMessage(), '1 passed') || !str_contains($error->getMessage(), '2 expected')) {
                throw $error;
            }
            $actual = 'missing id';
        }
        check($case, [$actual, $events], [$result, $expected]);
    };

    $first = ['first', false, [null]];
    $probe('cold', $optional, [], $first, []);
    $probe('warm', $optional, [], $first, []);
    $probe('named', $optional, ['id' => '42'], ['first', false, ['42']], []);
    $probe('positional', $optional, ['skip' => null, 'slug' => '0'], ['first', false, ['0']], []);
    $probe('extras', $optional, ['other' => 'a', 'id' => 'b', 8 => 'c'], ['first', false, ['a', 'b', 'c']], []);
    $probe('empty again', $optional, [], $first, []);
    $short = new Route('GET', 'short/{id?}', function (Request $request, ?string $id = null) {
        return [$request->path(), $id, func_num_args()];
    });
    $probe('short cold', $short, [], ['first', null, 2], []);
    $probe('short warm', $short, [], ['first', null, 2], []);
    $probe('short named', $short, ['id' => '42'], ['first', '42', 2], []);
    $probe('required cold', $required, ['id' => '1'], ['first', '1'], ['called']);
    $probe('required warm', $required, ['slug' => '2'], ['first', '2'], ['called']);

    $app->instance('request', Request::create('/second'));
    $app->beforeResolving(Request::class, function () use (&$events) {
        $events[] = 'request';
    });
    $app->beforeResolving(Pricing::class, function () use (&$events) {
        $events[] = 'pricing';
    });
    $app->resolving(Pricing::class, function () use (&$events) {
        $events[] = 'resolved';
    });
    $fail = false;
    $app->afterResolving(Pricing::class, function () use (&$events, &$fail) {
        $events[] = 'after';
        if ($fail) {
            throw new DomainException('pricing failed');
        }
    });
    $pricing = ['pricing', 'resolved', 'after'];
    $second = ['second', false, [null]];
    $probe('late callbacks', $optional, [], $second, ['request', ...$pricing]);
    $supplied = new Pricing();
    $probe('route request', $optional, ['request' => $original], $first, $pricing);
    $probe('route pricing', $optional, ['pricing' => $supplied], ['second', true, [null]], ['request']);
    $probe('route both', $optional, [$original, $supplied, '3'], ['first', true, ['3']], []);

    $mutate = false;
    $app->bind(Pricing::class, function () use (&$events, &$mutate, $optional) {
        $events[] = 'factory';
        if ($mutate) {
            $optional->setParameter('id', 'changed');
        }
        return new Pricing();
    });
    $bound = ['request', 'pricing', 'factory', 'resolved', 'after'];
    $probe('new binding', $optional, [], $second, $bound);
    $fail = true;
    $probe('callback error', $optional, [], 'pricing failed', $bound);
    $fail = false;
    $probe('recovery', $optional, [], $second, $bound);

    // Resolution uses a snapshot. Mutations during make() apply to the next dispatch.
    $mutate = true;
    $probe('mutation', $optional, ['id' => 'old'], ['second', false, ['old']], $bound);
    $mutate = false;
    $events = [];
    check('next dispatch', [dispatchRoute($dispatcher, $optional), $events], [['second', false, ['changed']], $bound]);

    $probe('missing scalar', $required, [], 'missing id', ['request']);
    $probe('action error', $required, ['id' => 'fail'], 'action failed', ['request', 'called']);
    $probe('action recovery', $required, [7 => 'ok'], ['second', 'ok'], ['request', 'called']);

    $app->afterResolvingAttribute(Config::class, function (Config $attribute, $value) use (&$events) {
        $events[] = [$attribute->key, $value];
    });
    $attribute = new Route('GET', 'attribute', function (Request $request, #[Config('probe.id')] ?string $id = null) {
        return [$request->path(), $id];
    });
    foreach (['a', 'b'] as $value) {
        $app['config']->set('probe.id', $value);
        $probe("attribute $value", $attribute, [], ['second', $value], ['request', ['probe.id', $value]]);
    }
    $variadic = new Route('GET', 'many', fn (Request $request, string ...$ids) => $ids);
    $probe('variadic empty', $variadic, [], [], ['request']);
    $probe('variadic', $variadic, ['a' => '1', 'b' => '2'], ['1', '2'], ['request']);
    $reference = new Route('GET', 'reference', function (Request $request, string &$id) {
        $id .= '!';
        return [$id];
    });
    $probe('by reference', $reference, ['id' => 'x'], ['x!'], ['request']);
    $probe('by reference warm', $reference, ['id' => 'y'], ['y!'], ['request']);
    check('route unchanged', $reference->parameters(), ['id' => 'y']);
    $defaults = new Route('GET', 'defaults', function (Request $request, ?Pricing $pricing = null, int $count = 7) {
        return [$pricing, $count, func_num_args()];
    });
    $probe('defaults', $defaults, [], [null, 7, 3], ['request']);
    $probe('defaults warm', $defaults, ['count' => 12], [null, 12, 3], ['request']);

    $custom = new class($app) extends CallableDispatcher {
        protected function resolveParameters(Route $route, $callable) {
            return [Request::create('/custom'), 'override'];
        }
    };
    $events = [];
    check('dispatcher override', [dispatchRoute($custom, $required), $events], [['custom', 'override'], ['called']]);
    $route = new class('GET', 'custom', $required->getAction('uses')) extends Route {
        public function parametersWithoutNulls() {
            return ['custom' => 'override'];
        }
    };
    $probe('route override', $route, [], ['second', 'override'], ['request', 'called']);
    $container = new class extends Container {
        public array $dependencies = [];
        public function fireAfterResolvingAttributeCallbacks(array $attributes, $object) {
            $this->dependencies[] = $object::class;
        }
    };
    $container->instance(Request::class, $original);
    $container->instance(Pricing::class, $supplied);
    $optional->parameters = [];
    $actual = dispatchRoute(new CallableDispatcher($container), $optional);
    check('container override', [$actual, $container->dependencies],
        [['first', true, [null]], [Request::class, Pricing::class, stdClass::class]]);

    // Release each closure before allocating the next so object IDs can be reused.
    $changing = new Route('GET', 'changing', $required->getAction('uses'));
    $changing->parameters = [];
    for ($i = 0; $i < 32; $i++) {
        $changing->setAction([]);
        $changing->setAction(['uses' => $i % 2
            ? fn (Request $request, ?string $id = null) => [$i, $request->path(), func_num_args()]
            : fn (Pricing $pricing) => [$i, $pricing::class, func_num_args()]]);
        $expected = $i % 2 ? [$i, 'second', 2] : [$i, Pricing::class, 1];
        if (dispatchRoute($dispatcher, $changing) !== $expected) {
            throw new RuntimeException("Stale closure at iteration $i");
        }
    }
    echo "new identities ", $i, "\n";

    // The first resolution supplies Pricing. Laravel skips a second make()
    // before PHP rejects that first argument as an invalid Request.
    $app->instance(Request::class, new Pricing());
    $app->beforeResolving(Request::class, function () use (&$events) {
        $events[] = 'wrong request';
    });
    $events = [];
    try {
        dispatchRoute($dispatcher, $optional);
        throw new RuntimeException('Accepted Pricing as Request');
    } catch (TypeError $error) {
        if (!str_contains($error->getMessage(), 'Argument #1 ($request)')
            || !str_contains($error->getMessage(), Pricing::class.' given')) {
            throw $error;
        }
        check('already injected', $events, ['wrong request']);
    }
} catch (Throwable $error) {
    fwrite(STDERR, $error."\n");
    exit(1);
}

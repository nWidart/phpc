<?php
// Compare stdout under stock and staged Laravel with separate private state.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Events\Terminating;
use Illuminate\Foundation\Http\Kernel as HttpKernel;
use Illuminate\Http\Request;
use Illuminate\Http\Response;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_termination.php APP_ROOT\n");
    exit(2);
}

function check(string $case, array $expected): void {
    $actual = Step::$events;
    Step::$events = [];
    if ($actual !== $expected) {
        throw new AssertionError("$case expected ".json_encode($expected).", got ".json_encode($actual));
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR), "\n";
}

class Step {
    public static array $events = [];
    protected int $handled = 0;

    public function __construct() {
        self::$events[] = '+'.static::class;
    }

    public function handle($request, $next) {
        ++$this->handled;
        self::$events[] = static::class.'()';
        return $next($request);
    }
}

// No terminate method. Its constructor can still change the next resolution.
final class Silent extends Step {
    public static ?Closure $onConstruct = null;

    public function __construct() {
        parent::__construct();
        if (self::$onConstruct) {
            (self::$onConstruct)();
        }
    }
}

class Terminable extends Step {
    public function terminate($request, $response) {
        if ($request->path() !== 'termination' || $response->getStatusCode() !== 202) {
            throw new AssertionError('Unexpected termination arguments');
        }
        self::$events[] = static::class.'@'.$this->handled;
    }
}

final class Dependency {
    public function __construct(public string $name) {}
}

final class ConstructorFailure extends DomainException {}

final class Injected extends Terminable {
    public static ?Closure $onTerminate = null;
    public static bool $fail = false;

    public function __construct(Dependency $dependency) {
        parent::__construct();
        self::$events[] = $dependency->name;
        if (self::$fail) {
            throw new ConstructorFailure();
        }
    }

    public function terminate($request, $response) {
        parent::terminate($request, $response);
        if (self::$onTerminate) {
            (self::$onTerminate)();
        }
    }
}

final class Tail extends Step {
    public function __construct(Dependency $dependency) {
        parent::__construct();
        self::$events[] = $dependency->name;
    }
}

final class Outer extends Terminable {}
final class Replacement extends Terminable {}

function checkKernel(Application $app, HttpKernel $kernel): void {
    if ($app::class !== Application::class || $kernel::class !== HttpKernel::class) {
        throw new AssertionError('Expected the stock Application and HTTP kernel classes');
    }
    $kernel->setGlobalMiddleware([Outer::class]);
    $app['router']->get('/termination', fn () => new Response('ok', 202))
        ->middleware([Silent::class, Injected::class, Tail::class]);
    $app['events']->listen(Terminating::class, fn () => Step::$events[] = 'terminating');
    $app->terminating(fn () => Step::$events[] = 'done');

    // Keep handle and terminate on the same kernel. Install changes only after
    // dispatch so the first resolution in the changed state is termination.
    $run = function (string $case, array $expected, ?Closure $change = null) use ($app, $kernel) {
        $app->instance(Dependency::class, new Dependency('original'));
        $request = Request::create('/termination');
        $response = $kernel->handle($request);
        if ($response->getStatusCode() !== 202 || $response->getContent() !== 'ok') {
            throw new AssertionError("$case dispatch failed");
        }
        check("$case handle", [
            '+Outer', 'Outer()', '+Silent', 'Silent()', '+Injected', 'original', 'Injected()',
            '+Tail', 'original', 'Tail()',
        ]);
        if ($change) {
            $change();
        }
        try {
            $kernel->terminate($request, $response);
        } catch (ConstructorFailure) {
            Step::$events[] = 'caught';
        }
        check("$case terminate", ['terminating', ...$expected]);
    };

    // @0 means a fresh object, @1 means the very instance used by handle.
    $end = ['+Outer', 'Outer@0', 'done'];
    $start = ['+Silent', '+Injected', 'original', 'Injected@0'];
    $normal = [...$start, '+Tail', 'original', ...$end];
    $run('cold', $normal);
    $run('warm', $normal);
    $run('changed dependency', ['+Silent', '+Injected', 'changed', 'Injected@0', '+Tail', 'changed', ...$end],
        fn () => $app->instance(Dependency::class, new Dependency('changed')));

    $run('constructor rebind', ['+Silent', '+Replacement', 'Replacement@0', '+Tail', 'original', ...$end],
        function () use ($app) {
            Silent::$onConstruct = fn () => $app->bind(Injected::class, Replacement::class);
        });
    Silent::$onConstruct = null;
    unset($app[Injected::class]);

    $run('terminate dependency', [...$start, '+Tail', 'late', ...$end],
        function () use ($app) {
            Injected::$onTerminate = fn () => $app->instance(Dependency::class, new Dependency('late'));
        });
    Injected::$onTerminate = null;

    $run('terminate rebind', [...$start, '+Replacement', 'Replacement@0', ...$end],
        function () use ($app) {
            Injected::$onTerminate = fn () => $app->bind(Tail::class, Replacement::class);
        });
    Injected::$onTerminate = null;
    unset($app[Tail::class]);

    $run('throw', ['+Silent', '+Injected', 'original', 'caught'], fn () => Injected::$fail = true);
    Injected::$fail = false;
    $run('recovery', $normal);

    $app->singleton(Outer::class);
    $run('singleton', [...$start, '+Tail', 'original', 'Outer@1', 'done']);
    unset($app[Outer::class]);

    $run('extend', [...$start, '+Tail', 'original', 'extend', '+Replacement', 'Replacement@0', ...$end],
        function () use ($app) {
            $app->extend(Tail::class, function (Tail $tail) {
                Step::$events[] = 'extend';
                return new Replacement();
            });
        });
    $app->forgetExtenders(Tail::class);

    $run('callbacks', [...$start, '+Tail', 'original', 'resolving', 'after', ...$end],
        function () use ($app) {
            $app->resolving(Tail::class, fn () => Step::$events[] = 'resolving');
            $app->afterResolving(Tail::class, fn () => Step::$events[] = 'after');
        });

    // beforeResolving disables warm DI plans. Check this fallback separately.
    $kernel->setGlobalMiddleware([Injected::class]);
    $app->beforeResolving(Dependency::class, fn () => Step::$events[] = 'before dependency');
    $kernel->terminate(Request::create('/termination'), new Response('ok', 202));
    check('before callback', ['terminating', 'before dependency', '+Injected', 'original', 'Injected@0', 'done']);
}

function checkOverrides(Application $app): void {
    $request = Request::create('/termination');
    $response = new Response('ok', 202);
    $kernel = new class($app, $app['router']) extends HttpKernel {
        protected function parseMiddleware($middleware) {
            Step::$events[] = 'parse '.$middleware;
            return [Replacement::class, []];
        }
    };
    $kernel->setGlobalMiddleware([Tail::class, 'Tail:one,two']);
    $kernel->terminate($request, $response);
    check('custom kernel', ['terminating', 'parse Tail', '+Replacement', 'Replacement@0',
        'parse Tail:one,two', '+Replacement', 'Replacement@0', 'done']);

    $custom = new class($app->basePath()) extends Application {
        public function make($abstract, array $parameters = []) {
            if ($abstract === Tail::class) {
                Step::$events[] = 'make Tail';
                return new Replacement();
            }
            return parent::make($abstract, $parameters);
        }
    };
    $kernel = new HttpKernel($custom, $custom['router']);
    $kernel->setGlobalMiddleware([Tail::class]);
    $kernel->terminate($request, $response);
    check('custom application', ['make Tail', '+Replacement', 'Replacement@0']);
}

interface Observed {}
interface LastDependency {}
final class Fresh implements LastDependency {}
final class Consumer implements Observed {
    public function __construct(public Dependency $first, public LastDependency $last) {
        Step::$events[] = 'new '.$first->name;
    }
}

function checkTransientPlans(): void {
    $app = new Application();
    $app->instance(Dependency::class, new Dependency('first'));
    $app->bind(LastDependency::class, function () {
        Step::$events[] = 'factory';
        return new Fresh();
    });
    $first = $app->make(Consumer::class);
    $second = $app->make(Consumer::class);
    check('nested factory', ['factory', 'new first', 'factory', 'new first']);
    if ($first->last === $second->last || !$app->resolved(Consumer::class)) {
        throw new AssertionError('Transient dependency shared or parent not resolved');
    }

    $app->bind(LastDependency::class, function () {
        Step::$events[] = 'throw';
        throw new ConstructorFailure();
    });
    try {
        $app->make(Consumer::class);
        throw new AssertionError('Missing factory exception');
    } catch (ConstructorFailure) {
        check('no replay', ['throw']);
    }
    unset($app[LastDependency::class]);
    try {
        $app->make(Consumer::class);
        throw new AssertionError('Missing interface unexpectedly resolved');
    } catch (\Illuminate\Contracts\Container\BindingResolutionException $error) {
        Step::$events[] = $error->getMessage();
        check('build stack', ['Target [LastDependency] is not instantiable while building [Consumer].']);
    }

    $app->instance(Dependency::class, new Dependency('replacement'));
    $app->bind(LastDependency::class, function ($app) {
        $app->resolving(Observed::class, fn () => Step::$events[] = 'interface');
        $app->afterResolving('LateConsumer', fn () => Step::$events[] = 'late');
        return new Fresh();
    });
    $app->make(Consumer::class);
    check('nested registration', ['new replacement', 'interface']);
    class_alias(Consumer::class, 'LateConsumer');
    $app->instance(LastDependency::class, new Fresh());
    $app->make(Consumer::class);
    check('new class alias', ['new replacement', 'interface', 'late']);

    $app = new Application();
    $app->make(Silent::class);
    $app->make(Silent::class);
    check('warm', ['+Silent', '+Silent']);
    Silent::$onConstruct = function () use ($app) {
        $app->resolving(fn () => Step::$events[] = 'global');
        $app->afterResolving(fn () => Step::$events[] = 'global after');
        $app->extend(Silent::class, function ($object) {
            Step::$events[] = 'extend self';
            return $object;
        });
    };
    $app->make(Silent::class);
    Silent::$onConstruct = null;
    check('constructor registration', ['+Silent', 'extend self', 'global', 'global after']);
}

try {
    define('LARAVEL_START', microtime(true));
    require $argv[1].'/vendor/autoload.php';
    $app = require $argv[1].'/bootstrap/app.php';
    $kernel = $app->make(Kernel::class);
    $app->instance('request', Request::create('/'));
    $kernel->bootstrap();
    checkKernel($app, $kernel);
    checkOverrides($app);
    checkTransientPlans();
} catch (Throwable $error) {
    // Limit diagnostics to synthetic events. Framework traces may include secrets.
    $detail = $error instanceof AssertionError && $error->getFile() === __FILE__
        ? $error->getMessage() : $error::class.' at '.basename($error->getFile()).':'.$error->getLine();
    fwrite(STDERR, $detail."\n");
    exit(1);
}

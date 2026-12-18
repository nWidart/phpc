<?php
// Compare stdout under stock and reusable Laravel with separate private state.
declare(strict_types=1);

use Illuminate\Container\Container;
use Illuminate\Contracts\Cookie\QueueingFactory;
use Illuminate\Contracts\Encryption\Encrypter;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Contracts\Routing\Registrar;
use Illuminate\Cookie\Middleware\AddQueuedCookiesToResponse;
use Illuminate\Cookie\Middleware\EncryptCookies;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Http\Middleware\PreventRequestForgery;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Routing\Middleware\SubstituteBindings;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_injected.php APP_ROOT\n");
    exit(2);
}

function check(bool $ok, string $case): void
{
    if (!$ok) {
        fwrite(STDERR, "Injected middleware check failed at $case\n");
        exit(1);
    }
}

function checkKernel(Application $app): void
{
    $app->instance('request', Request::create('/'));
    $kernel = $app->make(Kernel::class);
    $kernel->bootstrap();
    $kernel->setGlobalMiddleware([]);
    $layers = [EncryptCookies::class, AddQueuedCookiesToResponse::class, SubstituteBindings::class];
    $app['router']->bind('item', fn ($value) => "bound-$value");
    $app['router']->get('/injected/{item}', function (Request $request, $item) use ($app) {
        $app['cookie']->queue('probe', $item);
        return new Response($item.'/'.($request->cookie('probe') ?? 'none'));
    })->middleware($layers);

    $cookies = [];
    $previous = 'none';
    foreach (['cold', 'warm', 'late'] as $case) {
        $request = Request::create("/injected/$case", 'GET', [], $cookies);
        $response = $kernel->handle($request);
        check($response->getStatusCode() === 200 && $response->getContent() === "bound-$case/$previous",
            "$case binding and incoming cookie");
        $queued = $response->headers->getCookies();
        $previous = "bound-$case";
        check(count($queued) === 1 && $queued[0]->getName() === 'probe' && $queued[0]->getValue() !== $previous,
            "$case queued encrypted cookie");
        $cookies = ['probe' => $queued[0]->getValue()];

        // Even middleware without terminate() must be resolved again with the new hooks.
        $events = [];
        if ($case === 'late') {
            foreach ($layers as $class) {
                $app->afterResolving($class, static function ($layer) use (&$events) {
                    $events[] = $layer::class;
                });
            }
        }
        $kernel->terminate($request, $response);
        check($events === ($case === 'late' ? $layers : []), "$case termination hooks");
        echo $response->getContent(), ' terminate [', implode(', ', $events), "]\n";
    }
}

function checkWrongType(Application $app, string $class, string $contract, string $property): void
{
    try {
        $app->make($class);
        check(false, "$class accepted stdClass");
    } catch (TypeError $error) {
        $constructor = new ReflectionMethod($class, '__construct');
        check($error->getFile() === $constructor->getFileName() && $error->getLine() === $constructor->getStartLine(),
            "$class constructor location");
        // Compare both the declaration and the caller, stripping only the variable fixture root.
        $caller = $error->getTrace()[0];
        $build = new ReflectionMethod(Container::class, 'build');
        check($caller['file'] === $build->getFileName() && $caller['line'] >= $build->getStartLine()
            && $caller['line'] <= $build->getEndLine(), "$class constructor caller");
        check($error->getMessage() === $class.'::__construct(): Argument #1 ($'.$property.') must be of type '
            .$contract.', stdClass given, called in '.$caller['file'].' on line '.$caller['line'], "$class type error");
        echo $class, ' TypeError ', basename($error->getFile()), ':', $error->getLine(),
            ' from ', basename($caller['file']), ':', $caller['line'], "\n";
    }
}

function checkInjection(string $class, string $contract, string $key, string $property, object $original): void
{
    $app = new Application();
    check($app->getAlias($contract) === $key, "$class core alias");
    $app->instance($key, $original);
    $field = new ReflectionProperty($class, $property);
    $seen = [];
    $resolve = static function (string $case, object $expected) use ($app, $class, $field, &$seen) {
        $layer = $app->make($class);
        check($layer::class === $class && !in_array($layer, $seen, true), "$class $case identity");
        check($app->resolved($class) && !$app->bound($class), "$class $case transient");
        check($field->getValue($layer) === $expected, "$class $case dependency");
        if ($layer instanceof EncryptCookies) {
            check(!$layer->isDisabled('probe'), "$class $case leaked exclusions");
            $layer->disableFor('probe');
        }
        $seen[] = $layer;
        return $layer;
    };

    $first = $resolve('cold', $original);
    $resolve('warm', $original);
    $replacement = clone $original;
    $app->instance($key, $replacement);
    $resolve('replacement', $replacement);
    check($field->getValue($first) === $original, "$class old instance changed");
    $app->instance($key, new stdClass());
    checkWrongType($app, $class, $contract, $property);
    $app->instance($key, $original);
    $resolve('recovery', $original);

    $app->instance('alternate', $replacement);
    $app->alias('alternate', $contract);
    $resolve('retargeted alias', $replacement);
    $app->alias($key, $contract);
    $resolve('restored alias', $original);

    // Install each hook alone so a fallback for one cannot hide a missed guard for another.
    $calls = [];
    $app->beforeResolving($contract, static function ($abstract, $parameters, $container) use (&$calls, $replacement) {
        $calls[] = [$abstract, $parameters, $container];
        $container->instance($abstract, $replacement);
    });
    $resolve('before dependency', $replacement);
    check($calls === [[$key, [], $app]], "$class dependency hook");

    $app = new Application();
    $app->instance($key, $original);
    $app->make($class);
    $warm = $app->make($class);
    $calls = [];
    $app->resolving($class, static function ($layer, $container) use (&$calls) {
        $calls[] = [$layer, $container];
    });
    $next = $app->make($class);
    check($next !== $warm && $calls === [[$next, $app]], "$class resolving hook");
    echo $class, " fresh, replacement, recovery, aliases, hooks\n";
}

try {
    define('LARAVEL_START', microtime(true));
    require $argv[1].'/vendor/autoload.php';
    $app = require $argv[1].'/bootstrap/app.php';
    checkKernel($app);
    $jar = $app['cookie'];
    $encrypter = $app['encrypter'];
    $router = $app['router'];
    checkInjection(AddQueuedCookiesToResponse::class, QueueingFactory::class, 'cookie', 'cookies', $jar);
    checkInjection(EncryptCookies::class, Encrypter::class, 'encrypter', 'encrypter', $encrypter);
    checkInjection(SubstituteBindings::class, Registrar::class, 'router', 'router', $router);

    // A hit on the first dependency must not commit to a bad second one.
    $pair = new Application();
    $pair->instance('encrypter', $encrypter);
    $class = PreventRequestForgery::class;
    $appField = new ReflectionProperty($class, 'app');
    $cryptoField = new ReflectionProperty($class, 'encrypter');
    $cold = $pair->make($class);
    $changed = clone $encrypter;
    $pair->instance('encrypter', $changed);
    $warm = $pair->make($class);
    check($cold !== $warm && $appField->getValue($warm) === $pair &&
        $cryptoField->getValue($cold) === $encrypter && $cryptoField->getValue($warm) === $changed,
        'two live dependencies');
    $pair->instance('encrypter', new stdClass());
    try {
        $pair->make($class);
        check(false, 'accepted invalid second dependency');
    } catch (TypeError $error) {
        $caller = $error->getTrace()[0];
        $build = new ReflectionMethod(Container::class, 'build');
        check(str_contains($error->getMessage(), 'Argument #2 ($encrypter)') &&
            $caller['file'] === $build->getFileName() && $caller['line'] >= $build->getStartLine()
            && $caller['line'] <= $build->getEndLine(), 'second dependency caller');
        echo 'second dependency TypeError from ', basename($caller['file']), ':', $caller['line'], "\n";
    }
    $pair->instance('encrypter', $encrypter);
    check($cryptoField->getValue($pair->make($class)) === $encrypter, 'second dependency recovery');

    final class CountingQueue extends AddQueuedCookiesToResponse
    {
        public static array $constructed = [];

        public function __construct(QueueingFactory $cookies)
        {
            parent::__construct($cookies);
            self::$constructed[] = $cookies;
        }
    }

    final class CustomEncryption extends EncryptCookies
    {
        public function __construct(Encrypter $encrypter)
        {
            parent::__construct($encrypter);
            $this->disableFor('custom');
        }
    }

    $app = new Application();
    $app->instance('encrypter', $encrypter);
    $jars = [$jar, clone $jar, clone $jar];
    foreach ($jars as $i => $current) {
        $app->instance('cookie', $current);
        check($app->make(CountingQueue::class)::class === CountingQueue::class, "queue subclass $i");
        $layer = $app->make(CustomEncryption::class);
        check($layer::class === CustomEncryption::class && $layer->isDisabled('custom') && !$layer->isDisabled('probe'),
            "encryption subclass $i");
        $layer->disableFor('probe');
    }
    check(CountingQueue::$constructed === $jars, 'subclass constructor order and arguments');
    echo "subclass constructors and exclusions\n";
} catch (Throwable $error) {
    // Keep exception arguments and environment values out of the transcript.
    fwrite(STDERR, $error::class.' at '.basename($error->getFile()).':'.$error->getLine()."\n");
    exit(1);
}

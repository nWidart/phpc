<?php
// Run unchanged against the stock and staged Laravel projects with private state.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Exceptions\HttpResponseException;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Routing\Pipeline;

function check(string $case, mixed $actual, mixed $expected): void {
    if ($actual !== $expected) {
        throw new RuntimeException("$case expected ".var_export($expected, true).", got ".var_export($actual, true));
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES), "\n";
}

class Step {
    public static array $events = [];
    public function __construct() {
        self::$events[] = '+'.static::class;
    }
    public function handle($value, $next, ...$params) {
        self::$events[] = static::class.'('.implode('|', $params).')';
        $result = $next($value);
        self::$events[] = '-'.static::class;
        return $result;
    }
}

class FirstStep extends Step {
    public function terminate($request, $response) {
        self::$events[] = static::class.'@'.$request->path().'/'.$response->getStatusCode();
    }
}
final class LastStep extends FirstStep {}
final class ReboundStep extends FirstStep {}

function checkRouter($router): void {
    $router->aliasMiddleware('pick', FirstStep::class);
    $router->middlewareGroup('inner', ['pick:a,b']);
    $router->middlewareGroup('outer', ['LastStep', 'inner', 'LastStep']);
    $router->middlewarePriority = ['FirstStep', 'LastStep'];
    $resolve = fn () => $router->resolveMiddleware(['outer']);
    for ($i = 0; $i < 2; ++$i) {
        check('nested', $resolve(), ['FirstStep:a,b', 'LastStep']);
    }
    // These are also positive native controls. A reorder or an inherited
    // priority must still reach Laravel's sorter.
    $router->middlewareGroup('flat', ['pick', 'LastStep']);
    for ($i = 0; $i < 2; ++$i) {
        check('flat', $router->resolveMiddleware(['flat']), ['FirstStep', 'LastStep']);
    }
    $router->aliasMiddleware('pick', Step::class);
    check('flat changed alias', $router->resolveMiddleware(['flat']), ['Step', 'LastStep']);
    $router->aliasMiddleware('pick', FirstStep::class);
    $router->middlewareGroup('flat', ['LastStep', 'pick']);
    check('flat reordered', $router->resolveMiddleware(['flat']), ['FirstStep', 'LastStep']);
    check('inherited', $router->resolveMiddleware(['LastStep', 'ReboundStep']), ['ReboundStep', 'LastStep']);
    $router->middlewarePriority = ['LastStep', 'FirstStep'];
    check('flat changed priority', $router->resolveMiddleware(['flat']), ['LastStep', 'FirstStep']);
    $router->middlewarePriority = ['FirstStep', 'LastStep'];
    check('flat excluded', $router->resolveMiddleware(['flat'], ['LastStep']), ['FirstStep']);

    // Inside a group Laravel drops the parameter "0", but direct aliases keep it.
    $router->middlewareGroup('inner', ['pick:0', 'Step']);
    check('group', $resolve(), ['FirstStep', 'LastStep', 'Step']);
    $router->aliasMiddleware('pick', ReboundStep::class);
    check('alias', $resolve(), ['ReboundStep', 'LastStep', 'Step']);
    $router->middlewarePriority = ['LastStep', 'FirstStep'];
    check('priority', $resolve(), ['LastStep', 'ReboundStep', 'Step']);
    check('excluded group', $router->resolveMiddleware(['outer', 'Step:x'], ['inner']), ['Step:x']);
    check('excluded parent', $router->resolveMiddleware(['outer'], ['FirstStep']), ['Step']);

    $inline = fn ($value, $next) => $next($value);
    $router->aliasMiddleware('inline', $inline);
    check('closure', $router->resolveMiddleware(['inline', $inline, 'pick:0'], ['pick']), [$inline, 'ReboundStep:0']);

    // Mutate array elements in place without calling any registration method.
    $member = 'FirstStep';
    $name = 'Step';
    $exclude = 'ReboundStep';
    $priority = 'LastStep';
    $router->middlewareGroup('live', [&$member, 'LastStep']);
    $router->middlewarePriority = [&$priority, 'FirstStep'];
    $names = ['live', &$name];
    $excluded = [&$exclude];
    for ($i = 0; $i < 2; ++$i) {
        check('exclusion', $router->resolveMiddleware($names, $excluded), ['LastStep', 'FirstStep', 'Step']);
    }
    $exclude = 'LastStep';
    check('changed exclusion', $router->resolveMiddleware($names, $excluded), ['FirstStep', 'Step']);
    for ($i = 0; $i < 2; ++$i) {
        check('references', $router->resolveMiddleware($names), ['LastStep', 'FirstStep', 'Step']);
    }
    $priority = 'Step';
    check('changed priority', $router->resolveMiddleware($names), ['Step', 'FirstStep', 'LastStep']);
    $member = 'Step';
    check('changed member', $router->resolveMiddleware($names), ['Step', 'LastStep']);
    $name = 'FirstStep';
    check('changed input', $router->resolveMiddleware($names), ['Step', 'LastStep', 'FirstStep']);
}

function callablePipe($value, $next) {
    Step::$events[] = 'call';
    return $next($value.'!').'?';
}

function checkPipeline($app): void {
    $pipe = 'Step:a,,0:b';
    $gate = function ($value, $next) {
        return match ($value) {
            'stop!' => 'halt',
            'throw!' => throw new DomainException('failure'),
            default => $next($value),
        };
    };
    $pipeline = (new Pipeline($app))->through([&$pipe, 'callablePipe', $gate, 'LastStep'])
        ->finally(fn ($value) => Step::$events[] = "finally $value");
    foreach (['one', 'two', 'stop', 'throw'] as $value) {
        Step::$events = [];
        try {
            $result = $pipeline->send($value)->thenReturn();
        } catch (DomainException $error) {
            $result = $error->getMessage();
        }
        $tail = match ($value) {
            'stop' => ['-Step', 'finally stop', 'halt?'],
            'throw' => ['finally throw', 'failure'],
            default => ['+LastStep', 'LastStep()', '-LastStep', '-Step', "finally $value", "$value!?"],
        };
        check("pipeline $value", [...Step::$events, $result], ['+Step', 'Step(a||0:b)', 'call', ...$tail]);
    }
    $pipe = 'Step:changed';
    Step::$events = [];
    $result = $pipeline->send('stop')->thenReturn();
    check('changed pipe', [...Step::$events, $result],
        ['+Step', 'Step(changed)', 'call', '-Step', 'finally stop', 'halt?']);
    $app->bind(Step::class, ReboundStep::class);
    Step::$events = [];
    $result = $pipeline->send('stop')->thenReturn();
    check('rebound pipe', [...Step::$events, $result],
        ['+ReboundStep', 'ReboundStep(changed)', 'call', '-ReboundStep', 'finally stop', 'halt?']);
    unset($app[Step::class]);
}

function checkKernel($app, $kernel, $router): void {
    $kernel->setGlobalMiddleware(['LastStep:g']);
    $router->get('/probe', function () {
        Step::$events[] = 'route';
        if (request()->has('fail')) {
            throw new HttpResponseException(new Response('caught', 409));
        }
        return 'ok';
    })->middleware(['FirstStep:a,b', 'Step']);

    // Even non-terminable Step is constructed again at termination. A late
    // binding can give it a terminate method without changing the route.
    foreach (['cold', 'warm', 'rebind', 'exception'] as $case) {
        Step::$events = [];
        $fail = $case === 'exception';
        $request = Request::create($fail ? '/probe?fail=1' : '/probe');
        $response = $kernel->handle($request);
        if ($case === 'rebind') {
            $app->bind(Step::class, ReboundStep::class);
        }
        $kernel->terminate($request, $response);
        $handled = $fail ? 'ReboundStep' : 'Step';
        $status = $fail ? 409 : 200;
        $middle = in_array($case, ['rebind', 'exception'], true)
            ? ['+ReboundStep', "ReboundStep@probe/$status"] : ['+Step'];
        check("kernel $case", [$response->getContent(), ...Step::$events], [
            $fail ? 'caught' : 'ok', '+LastStep', 'LastStep(g)', '+FirstStep', 'FirstStep(a|b)',
            "+$handled", "$handled()", 'route', "-$handled", '-FirstStep', '-LastStep',
            '+FirstStep', "FirstStep@probe/$status", ...$middle, '+LastStep', "LastStep@probe/$status",
        ]);
    }
}

try {
    define('LARAVEL_START', microtime(true));
    require $argv[1].'/vendor/autoload.php';
    $app = require $argv[1].'/bootstrap/app.php';
    $kernel = $app->make(Kernel::class);
    $app->instance('request', Request::create('/'));
    $kernel->bootstrap();
    checkRouter($app['router']);
    checkPipeline($app);
    checkKernel($app, $kernel, $app['router']);
} catch (Throwable $error) {
    fwrite(STDERR, $error."\n");
    exit(1);
}

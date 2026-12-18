<?php
// Compare stdout under stock and staged Laravel with separate private state.
declare(strict_types=1);

use Illuminate\Container\Container;
use Illuminate\Contracts\Debug\ExceptionHandler;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Contracts\Support\Responsable;
use Illuminate\Foundation\Application;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Routing\Pipeline;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_pipeline.php APP_ROOT\n");
    exit(2);
}

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';

final class Gate {
    public static array $events = [];
    public static Closure $run;

    public function handle($value, Closure $next) {
        self::$events[] = 'gate '.($value instanceof Request ? $value->path() : $value);
        return (self::$run)($value, $next);
    }
}

function check(string $case, mixed $result, array $expected): void {
    $actual = [...Gate::$events, $result];
    Gate::$events = [];
    if ($actual !== $expected) {
        throw new AssertionError("$case failed");
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR), "\n";
}

final class Label {
    public function __construct(public string $name) {}
}

final class Tail {
    private int $calls = 0;

    public function __construct(private Label $label) {
        Gate::$events[] = '+'.$label->name;
    }

    public function handle($value, Closure $next) {
        Gate::$events[] = $this->label->name.'#'.(++$this->calls);
        return '['.$next($value).']';
    }

    public function alternate($value, Closure $next) {
        Gate::$events[] = 'alternate '.$this->label->name;
        return $next($value);
    }
}

function destination(string $name): Closure {
    return function ($value) use ($name) {
        Gate::$events[] = $name.' '.$value;
        return $name.'-'.$value;
    };
}

function checkContinuations(Application $app): void {
    $app->instance(Label::class, new Label('original'));
    $pipeline = (new Pipeline($app))->through([Gate::class, Tail::class])
        ->finally(fn ($value) => Gate::$events[] = 'finally '.$value);

    // Every run has the same plain class list. A stopped slice must not even
    // resolve its successor. Keep its continuation alive across later runs.
    Gate::$run = function ($value, $next) use (&$saved) {
        $saved = $next;
        return 'stopped';
    };
    check('stop', $pipeline->send('first')->then(destination('old')),
        ['gate first', 'finally first', 'stopped']);

    Gate::$run = fn ($value, $next) => $next('a').$next('b');
    check('twice', $pipeline->send('second')->then(destination('new')), [
        'gate second', '+original', 'original#1', 'new a', '+original', 'original#1', 'new b',
        'finally second', '[new-a][new-b]',
    ]);

    $app->instance(Label::class, new Label('rebound'));
    check('escaped', $saved('later'), ['+rebound', 'rebound#1', 'old later', '[old-later]']);

    // The destination and remaining pipes were captured, but container and
    // method are read from the live pipeline on every invocation.
    $other = new Container();
    $other->instance(Label::class, new Label('other'));
    $pipeline->setContainer($other)->via('alternate')->through([]);
    check('reuse empty', $pipeline->send('third')->thenReturn(), ['finally third', 'third']);
    check('escaped again', $saved('last'), ['+other', 'alternate other', 'old last', 'old-last']);

    $pipeline->setContainer($app)->via('handle')->through([Gate::class, Tail::class]);
    Gate::$run = function ($value, $next) use ($pipeline) {
        if ($value === 'inner') {
            return $next($value);
        }
        $inner = $pipeline->send('inner')->then(destination('nested'));
        return $inner.$next($value);
    };
    // Both finally callbacks observe the most recent send() on this instance.
    check('reentrant', $pipeline->send('outer')->then(destination('top')), [
        'gate outer', 'gate inner', '+rebound', 'rebound#1', 'nested inner', 'finally inner',
        '+rebound', 'rebound#1', 'top outer', 'finally inner', '[nested-inner][top-outer]',
    ]);

    // array_reduce snapshots each element before the first pipe runs. The
    // reference in the configured list still affects the next then().
    $tail = Tail::class;
    $pipeline->through([Gate::class, &$tail]);
    Gate::$run = function ($value, $next) use (&$tail) {
        $tail = DualPipe::class;
        return $next($value);
    };
    check('reference current', $pipeline->send('before')->thenReturn(),
        ['gate before', '+rebound', 'rebound#1', 'finally before', '[before]']);
    check('reference next', $pipeline->send('after')->thenReturn(),
        ['gate after', ['handle'], 'finally after', 'after']);
}

final class DualPipe {
    public function handle($value, Closure $next, ...$args) {
        Gate::$events[] = ['handle', ...$args];
        return $next($value);
    }

    public function __invoke($value, Closure $next) {
        Gate::$events[] = 'invoke';
        return $next($value);
    }

    public static function wrap($value, Closure $next) {
        Gate::$events[] = 'wrap';
        return $next('('.$value.')');
    }
}

function callablePipe($value, Closure $next) {
    Gate::$events[] = 'function';
    return $next(strtoupper($value));
}

function checkDispatch(Application $app): void {
    $app->instance(Label::class, new Label('via'));
    $pipeline = (new Pipeline($app))->send('input');
    // A plain string without a colon can still be callable.
    check('function', $pipeline->through(['callablePipe', DualPipe::class])->thenReturn(),
        ['function', ['handle'], 'INPUT']);
    check('mixed', $pipeline->through([
        DualPipe::class.':one,,two:three,',
        new DualPipe(),
        DualPipe::class.'::wrap',
        [DualPipe::class, 'wrap'],
        fn ($value, $next) => $next(strtoupper($value)),
        new Tail(new Label('object')),
    ])->thenReturn(), [
        '+object', ['handle', 'one', '', 'two:three', ''], 'invoke', 'wrap', 'wrap',
        'object#1', '[((INPUT))]',
    ]);
    check('via', $pipeline->through([Tail::class, DualPipe::class])->via('alternate')->thenReturn(),
        ['+via', 'alternate via', 'invoke', 'input']);
}

final class Reply implements Responsable {
    public function toResponse($request) {
        Gate::$events[] = 'convert '.$request->path();
        return new Response('converted', 201);
    }
}

final class ReplyPipe {
    public function handle($request, Closure $next) {
        return new Reply();
    }
}

final class BrokenPipe {
    public function handle($request, Closure $next) {
        throw new DomainException();
    }
}

final class Observer {
    public function handle($request, Closure $next) {
        $response = $next($request);
        Gate::$events[] = 'observed '.$response->getStatusCode();
        return $response;
    }
}

function checkLaterRequest(Application $app): void {
    // A fresh routing pipeline can run the same list while an older, already
    // invoked continuation is still reachable and callable.
    $pipes = [Gate::class, Observer::class, DualPipe::class];
    Gate::$run = function ($request, $next) use (&$saved) {
        $saved = $next;
        return $next($request);
    };
    $response = (new Pipeline($app))->send(Request::create('/first'))->through($pipes)
        ->then(fn ($request) => new Response('old-'.$request->path(), 201));
    check('first request', $response->getContent(), ['gate first', ['handle'], 'observed 201', 'old-first']);

    $app->bind(DualPipe::class, function () {
        Gate::$events[] = 'factory';
        return new DualPipe();
    });
    Gate::$run = function ($request, $next) use ($saved) {
        Gate::$events[] = $saved(Request::create('/again'))->getContent();
        return $next($request);
    };
    $response = (new Pipeline($app))->send(Request::create('/second'))->through($pipes)
        ->then(fn ($request) => new Response('new-'.$request->path(), 202));
    check('during later request', $response->getContent(), [
        'gate second', 'factory', ['handle'], 'observed 201', 'old-again',
        'factory', ['handle'], 'observed 202', 'new-second',
    ]);
    unset($app[DualPipe::class]);
}

final class Renderer implements ExceptionHandler {
    public function report(Throwable $e) {
        Gate::$events[] = 'report '.$e::class;
    }

    public function shouldReport(Throwable $e) {
        return true;
    }

    public function render($request, Throwable $e) {
        Gate::$events[] = 'render '.$request->path();
        return new Response('rendered', 422);
    }

    public function renderForConsole($output, Throwable $e) {
        throw new LogicException();
    }
}

function checkResponses(Application $app): void {
    $app->instance('request', Request::create('/bound'));
    $app->instance(ExceptionHandler::class, new Renderer());
    $pipeline = (new Pipeline($app))->send(Request::create('/sent'))
        ->finally(fn ($request) => Gate::$events[] = 'finally '.$request->path());
    $response = $pipeline->through([Observer::class, ReplyPipe::class])->thenReturn();
    check('responsable', $response->getContent(), ['convert bound', 'observed 201', 'finally sent', 'converted']);

    // Direct callables bypass handleCarry, unlike resolved middleware.
    $reply = new Reply();
    check('callable return', $pipeline->through([fn () => $reply])->thenReturn() === $reply,
        ['finally sent', true]);

    $response = $pipeline->through([Observer::class, BrokenPipe::class])->thenReturn();
    check('pipe exception', $response->exception::class,
        ['report DomainException', 'render sent', 'observed 422', 'finally sent', DomainException::class]);

    $error = new Error();
    $response = $pipeline->through([Observer::class])->then(fn () => throw $error);
    check('destination error', $response->exception === $error,
        ['report Error', 'render sent', 'observed 422', 'finally sent', true]);
}

function checkPropagation(): void {
    $container = new Container();
    $pipeline = (new Pipeline($container))->send(Request::create('/unhandled'))
        ->through([Observer::class, BrokenPipe::class])
        ->finally(fn () => Gate::$events[] = 'finally');
    try {
        $pipeline->thenReturn();
        throw new AssertionError('Expected unhandled middleware exception');
    } catch (DomainException $error) {
        check('no handler', $error::class, ['finally', DomainException::class]);
    }

    $container->instance(ExceptionHandler::class, new Renderer());
    $failure = new Error();
    $container->bind(BrokenPipe::class, function () use ($failure) {
        Gate::$events[] = 'resolve';
        throw $failure;
    });
    try {
        $pipeline->send('scalar')->thenReturn();
        throw new AssertionError('Expected resolution error');
    } catch (Error $error) {
        check('non-request', $error === $failure, ['resolve', 'finally', true]);
    }

    $pipeline->through([])->finally(fn () => throw $failure);
    try {
        $pipeline->then(destination('done'));
        throw new AssertionError('Expected finally error');
    } catch (Error $error) {
        check('finally throws', $error === $failure, ['done scalar', true]);
    }
}

final class ReferenceStep {
    public static ?Closure $saved = null;

    public function handle(&$value, &$next) {
        if (self::$saved === null) {
            self::$saved = $next;
        }
        Gate::$events[] = $next === self::$saved ? 'same' : 'different';
        $invoke = $next;
        $next = null;
        return $invoke(++$value);
    }
    public function __destruct() {
        Gate::$events[] = 'released';
    }
}

function checkLifetime(Application $app): void {
    Gate::$run = fn ($value, $next) => [$next($value), $next($value)];
    $pipeline = (new Pipeline($app))->send(3)->through([Gate::class, ReferenceStep::class])
        ->finally(fn ($value) => Gate::$events[] = 'finally '.$value);
    check('reference arguments', $pipeline->thenReturn(),
        ['gate 3', 'same', 'released', 'same', 'released', 'finally 3', [4, 4]]);
    ReferenceStep::$saved = null;
    check('first release', $pipeline->through([ReferenceStep::class])->thenReturn(),
        ['same', 'released', 'finally 3', 4]);
    ReferenceStep::$saved = null;

    // A named function can become callable only after dispatch starts.
    Gate::$run = function ($value, $next) {
        function liveFunction($value, $next) {
            Gate::$events[] = 'function';
            return $next($value);
        }
        return $next($value);
    };
    check('late function', $pipeline->through([Gate::class, 'liveFunction'])->thenReturn(),
        ['gate 3', 'function', 'finally 3', 3]);

    $container = new Container();
    $container->instance('db', new class {
        public function connection($name) {
            Gate::$events[] = $name;
            return $this;
        }
        public function transaction($run) {
            Gate::$events[] = 'begin';
            $value = $run();
            Gate::$events[] = 'commit';
            return $value;
        }
    });
    check('transaction', $pipeline->setContainer($container)->through([DualPipe::class])
        ->withinTransaction('test')->thenReturn(), ['test', 'begin', ['handle'], 'commit', 'finally 3', 3]);
}

final class Forward {
    public function handle($value, Closure $next) {
        return $next($value);
    }
}

function checkRelease(): void {
    $container = new Container();
    foreach ([1, 8, 16, 17] as $depth) {
        $pipes = array_fill(0, $depth, Forward::class);
        $payload = new stdClass();
        $end = fn ($value) => $value === $payload;
        $pipeline = (new Pipeline($container))->send($payload)->through($pipes);
        $refs = array_map(fn ($value) => WeakReference::create($value), [$pipeline, $end, $payload]);
        $result = $pipeline->then($end);
        unset($pipeline, $end, $payload);
        foreach ($refs as $ref) {
            if ($ref->get() !== null) {
                throw new AssertionError("Retained pipeline state at depth $depth");
            }
        }
        check("release $depth", $result, [true]);
    }
}

function checkOverrides(Application $app): void {
    $pipeline = new class($app) extends Pipeline {
        protected function pipes() {
            Gate::$events[] = 'pipes';
            return parent::pipes();
        }

        protected function carry() {
            Gate::$events[] = 'carry';
            return parent::carry();
        }

        protected function prepareDestination(Closure $destination) {
            Gate::$events[] = 'prepare';
            return parent::prepareDestination($destination);
        }

        protected function parsePipeString($pipe) {
            Gate::$events[] = 'parse '.$pipe;
            return [DualPipe::class, ['custom']];
        }

        protected function handleException($passable, Throwable $e) {
            Gate::$events[] = 'catch '.$e::class;
            return 'recovered';
        }

        protected function handleCarry($carry) {
            return strtoupper($carry);
        }
    };
    $pipeline->send('test')->through([BrokenPipe::class]);
    check('overrides', $pipeline->then(fn () => throw new LogicException()), [
        'pipes', 'carry', 'prepare', 'parse BrokenPipe', ['handle', 'custom'],
        'catch LogicException', 'RECOVERED',
    ]);
}

try {
    $app = require $argv[1].'/bootstrap/app.php';
    $kernel = $app->make(Kernel::class);
    $app->instance('request', Request::create('/'));
    $kernel->bootstrap();
    checkContinuations($app);
    checkDispatch($app);
    checkLaterRequest($app);
    checkLifetime($app);
    checkResponses($app);
    checkPropagation();
    checkOverrides($app);
    checkRelease();
} catch (Throwable $error) {
    // Framework messages and stack traces may include secrets.
    $detail = $error instanceof AssertionError && $error->getFile() === __FILE__
        ? $error->getMessage() : $error::class.' at '.basename($error->getFile()).':'.$error->getLine();
    fwrite(STDERR, $detail."\n");
    exit(1);
}

<?php
// One process per sample. Reuse the request, responses and destination.
declare(strict_types=1);

namespace Benchmark\Middleware;

use Closure;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Http\Response;
use Illuminate\Routing\Pipeline;
use InvalidArgumentException;
use RuntimeException;

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$request = Request::create('/quote', server: ['HTTP_ACCEPT' => 'application/json']);
$app->instance('request', $request);
$app->make(Kernel::class)->bootstrap();

// Plain class names exercise Laravel's normal container resolution and handle dispatch.
abstract class Step
{
    public static array $events = [];
    public static ?Response $stop = null;

    public function handle(Request $request, Closure $next): Response
    {
        self::$events[] = static::class;
        $result = self::$stop ?? $next($request);
        self::$events[] = static::class;
        return $result;
    }
}

final class Gate extends Step {}
final class Second extends Step {}
final class Third extends Step {}
final class Fourth extends Step {}
final class Fifth extends Step {}
final class Sixth extends Step {}
final class Seventh extends Step {}
final class Eighth extends Step {}

$pipes = [
    Gate::class, Second::class, Third::class, Fourth::class,
    Fifth::class, Sixth::class, Seventh::class, Eighth::class,
];
$depth = (int) $argv[2];
$stop = match ($argv[3]) {
    'stop' => true,
    'full' => false,
};
$count = (int) $argv[4];
$warmup = (int) $argv[5];
if ($depth < 1 || $depth > count($pipes) || min($count, $warmup) < 1) {
    throw new InvalidArgumentException('Invalid depth or sample size');
}
$pipes = array_slice($pipes, 0, $depth);
$response = new Response('ok');
$destination = static function (Request $received) use ($request, $response): Response {
    if ($received !== $request) {
        throw new RuntimeException('Request changed');
    }
    Step::$events[] = 'destination';
    return $response;
};
if ($stop) {
    Step::$stop = new Response('denied', 403);
}
$expected = Step::$stop ?? $response;
$order = $stop ? [Gate::class, Gate::class] : [...$pipes, 'destination', ...array_reverse($pipes)];

$elapsed = 0;
for ($i = -$warmup; $i < $count; ++$i) {
    Step::$events = [];
    $start = hrtime(true);
    $result = (new Pipeline($app))->send($request)->through($pipes)->then($destination);
    $duration = hrtime(true) - $start;
    if ($result !== $expected || $result->getStatusCode() !== ($stop ? 403 : 200) || Step::$events !== $order) {
        throw new RuntimeException("Unexpected response or pipeline order at iteration $i");
    }
    if ($i >= 0) {
        $elapsed += $duration;
    }
}
echo json_encode([
    'elapsed_ns' => $elapsed, 'order' => Step::$events, 'status' => $result->getStatusCode(),
    'laravel' => $app->version(), 'php' => PHP_VERSION,
], JSON_THROW_ON_ERROR), PHP_EOL;

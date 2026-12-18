<?php
// Test-only worker for a single inherited stream. Only the benchmark's
// fixed requests and, in returning mode, the last jar per slot are valid.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Routing\Middleware\SubstituteBindings;
use Illuminate\Support\Facades\Facade;
use Symfony\Component\HttpFoundation\Response;

enum Zone: string {
    case East = 'east';
    case West = 'west';
}

final class CountVisit {
    public function handle(Request $request, Closure $next): Response {
        $request->session()->increment('visits');
        return $next($request);
    }
}

function readCookies(array $expected): array {
    $line = fgets(STDIN, 8192);
    if ($line === false || !str_starts_with($line, 'Cookie: ') || !str_ends_with($line, "\r\n")) {
        throw new RuntimeException('Missing cookie header');
    }
    $cookies = [];
    foreach (explode('; ', substr($line, 8, -2)) as $pair) {
        [$name, $value] = array_pad(explode('=', $pair, 2), 2, null);
        if (!isset($expected[$name]) || isset($cookies[$name]) || $value !== rawurlencode($expected[$name])) {
            throw new RuntimeException('Invalid cookie');
        }
        $cookies[$name] = rawurldecode($value);
    }
    if (count($cookies) !== 2) {
        throw new RuntimeException('Incomplete jar');
    }
    return $cookies;
}

if ($argc !== 2 || !in_array($argv[1], ['--pool', '--returning'], true)) {
    exit(2);
}
$returning = $argv[1] === '--returning';
define('LARAVEL_START', microtime(true));
require __DIR__.'/vendor/autoload.php';
$app = require __DIR__.'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$kernel->bootstrap();
$paths = ['/quote'];
if ($returning) {
    $router = $app['router'];
    // Count before an invalid enum can short-circuit dispatch. Keep the web
    // stack in execution order so the native resolver needn't reorder it.
    $web = $router->getMiddlewareGroups()['web'];
    $bindings = array_search(SubstituteBindings::class, $web, true);
    if ($bindings === false) {
        exit(1);
    }
    array_splice($web, $bindings, 0, [CountVisit::class]);
    $router->middlewareGroup('web', $web);
    $router->bind('sku', static fn (string $sku) => 'ID-'.$sku);
    for ($i = 0; $i < 128; ++$i) {
        $router->get("catalog/$i".($i % 2 ? '/{id}' : ''), static fn () => abort(500))->middleware('web');
    }
    $router->get('catalog/status', static fn () => ['status' => 'ok'])->middleware('web');
    $router->get('items/{zone}/{sku}', static fn (Zone $zone, string $sku) =>
        ['zone' => $zone->value, 'sku' => $sku])->whereNumber('sku')->middleware('web');
    array_push($paths, '/catalog/status', '/items/east/7', '/items/west/0', '/items/north/8', '/absent');
}
$requests = [];
foreach ($paths as $path) {
    $requests["GET $path HTTP/1.1\r\n"] = $path;
}

$jars = $identities = [];
$slot = 0;
try {
    while (($line = fgets(STDIN, 128)) !== false) {
        if (!isset($requests[$line]) || fgets(STDIN, 128) !== "Host: localhost\r\n"
            || fgets(STDIN, 128) !== "Accept: application/json\r\n") {
            throw new RuntimeException('Unexpected request');
        }
        $path = $requests[$line];
        $cookies = [];
        if ($returning) {
            $client = fgets(STDIN, 128);
            if ($client === false || !preg_match('/\AX-Bench-Client: ([0-9]|[1-5][0-9]|6[0-3])\r\n\z/', $client, $match)) {
                throw new RuntimeException('Invalid client');
            }
            $slot = (int) $match[1];
            if (isset($jars[$slot])) {
                $cookies = readCookies($jars[$slot]);
            } elseif ($path !== '/quote') {
                throw new RuntimeException('Expected initial quote');
            }
        }
        if (fgets(STDIN, 3) !== "\r\n") {
            throw new RuntimeException('Invalid framing');
        }

        $request = Request::create($path, 'GET', cookies: $cookies,
            server: ['HTTP_ACCEPT' => 'application/json', 'HTTP_HOST' => 'localhost']);
        $response = $kernel->handle($request);
        $kernel->terminate($request, $response);
        $status = $response->getStatusCode();
        $missing = $path === '/absent';
        $expectedStatus = $missing || $path === '/items/north/8' ? 404 : 200;
        if ($status !== $expectedStatus || $request->hasSession() === $missing) {
            throw new RuntimeException('Unexpected response');
        }

        $jar = [];
        foreach ($response->headers->getCookies() as $cookie) {
            $jar[$cookie->getName()] = $cookie->getValue();
        }
        if ($missing) {
            if ($jar) {
                throw new RuntimeException('Cookie on missing route');
            }
        } else {
            if (count($jar) !== 2 || empty($jar['laravel-session']) || empty($jar['XSRF-TOKEN'])) {
                throw new RuntimeException('Unexpected response cookies');
            }
            $session = $request->session();
            $identity = [$session->getId(), $session->token()];
            if (!$identity[0] || !$identity[1]) {
                throw new RuntimeException('Missing session identity');
            }
            if ($cookies) {
                if ($identities[$slot] !== $identity) {
                    throw new RuntimeException('Session changed');
                }
            } elseif (in_array($identity[0], array_column($identities, 0), true)
                || in_array($identity[1], array_column($identities, 1), true)) {
                throw new RuntimeException('Session isolation failed');
            }
            $identities[$slot] = $identity;
            if ($returning) {
                $jars[$slot] = $jar;
                $response->headers->set('X-Bench-Visit', (string) $session->get('visits'));
            } else {
                // Fresh clients never return. Bound the array handler's storage.
                $session->getHandler()->destroy($session->getId());
            }
            // StartSession already saved. Its shared Store merges into these
            // attributes on the next start, even when the session ID changes.
            $session->flush();
        }
        $app['cookie']->flushQueuedCookies();
        $app->forgetScopedInstances();
        Facade::clearResolvedInstances();

        $body = $response->getContent();
        $response->headers->set('Content-Length', (string) strlen($body));
        $bytes = "HTTP/1.1 $status ".Response::$statusTexts[$status]."\r\n".$response->headers."\r\n".$body;
        while ($bytes !== '') {
            $n = fwrite(STDOUT, $bytes);
            if (!$n) {
                throw new RuntimeException('Write failed');
            }
            $bytes = substr($bytes, $n);
        }
    }
    if (!feof(STDIN)) {
        throw new RuntimeException('Read failed');
    }
} catch (Throwable $error) {
    // Do not hand protocol errors or their arguments to Laravel's renderer.
    fwrite(STDERR, 'Worker failed at line '.$error->getLine()."\n");
    exit(1);
}

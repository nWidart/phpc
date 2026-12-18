<?php
// Test fixture for a connected stream owned by transport.py. Only the
// scheduled GETs and the two cookies from the fixture are supported.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

enum Zone: string {
    case East = 'east';
    case West = 'west';
}

define('LARAVEL_START', microtime(true));
[, $root, $cycles, $mode] = $argv;
if ($root === '--embedded') {
    $root = __DIR__;
}
require $root.'/vendor/autoload.php';
$app = require $root.'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$kernel->bootstrap();
$router = $app['router'];
$router->bind('sku', static fn (string $sku) => 'ID-'.$sku);
for ($i = 0; $i < 128; ++$i) {
    $router->get("catalog/$i".($i % 2 ? '/{id}' : ''), static fn () => abort(500))->middleware('web');
}
$router->get('catalog/status', static fn () => ['status' => 'ok'])->middleware('web');
$router->get('items/{zone}/{sku}', static fn (Zone $zone, string $sku) =>
    ['zone' => $zone->value, 'sku' => $sku])->whereNumber('sku')->middleware('web');

$paths = [
    'q' => '/quote', 's' => '/catalog/status', 'a' => '/items/east/7',
    'b' => '/items/west/0', 'e' => '/items/north/8', 'm' => '/absent',
];
$cycle = 'qsabqaqsbqebqsamqbsq';
$script = 'qqqq'.str_repeat($cycle, (int) $cycles + 1);
$profile = $mode === 'profile';
$times = $identities = [];
for ($i = 0; $i < strlen($script); ++$i) {
    $client = $i % 4;
    $path = $paths[$script[$i]];
    if ($profile) $before = hrtime(true);
    $line = fgets(STDIN, 128);
    if ($profile) $received = hrtime(true);
    if ($line !== "GET $path HTTP/1.1\r\n" || fgets(STDIN, 128) !== "Host: localhost\r\n"
        || fgets(STDIN, 128) !== "Accept: application/json\r\n") {
        throw new RuntimeException("Unexpected request at $i");
    }
    $cookies = [];
    if ($i >= 4) {
        $line = fgets(STDIN, 8192);
        if (!str_starts_with($line, 'Cookie: ') || !str_ends_with($line, "\r\n")) {
            throw new RuntimeException("Missing cookie header at $i");
        }
        foreach (explode('; ', substr($line, 8, -2)) as $pair) {
            [$name, $value] = explode('=', $pair, 2);
            $cookies[$name] = rawurldecode($value);
        }
        if (count($cookies) !== 2 || !isset($cookies['XSRF-TOKEN'], $cookies['laravel-session'])) {
            throw new RuntimeException("Invalid cookie jar at $i");
        }
    }
    if (fgets(STDIN, 3) !== "\r\n") throw new RuntimeException("Invalid framing at $i");
    if ($profile) $parsed = hrtime(true);
    $request = Request::create($path, 'GET', cookies: $cookies,
        server: ['HTTP_ACCEPT' => 'application/json', 'HTTP_HOST' => 'localhost']);
    if ($profile) $created = hrtime(true);
    $response = $kernel->handle($request);
    if ($profile) $handled = hrtime(true);
    $kernel->terminate($request, $response);
    if ($profile) $terminated = hrtime(true);
    if ($request->hasSession() !== ($script[$i] !== 'm')) {
        throw new RuntimeException("Unexpected session at $i");
    }
    if ($request->hasSession()) {
        $session = $request->session();
        $identity = [$session->getId(), $session->token()];
        if (!$identity[0] || !$identity[1] || ($i >= 4 && $identities[$client] !== $identity)
            || ($i < 4 && (in_array($identity[0], array_column($identities, 0), true)
                || in_array($identity[1], array_column($identities, 1), true)))) {
            throw new RuntimeException("Session isolation failed at $i");
        }
        $identities[$client] = $identity;
        $session->flush();
    }
    if ($profile) $reset = hrtime(true);
    $body = $response->getContent();
    $status = $response->getStatusCode();
    $response->headers->set('Content-Length', (string) strlen($body));
    $bytes = "HTTP/1.1 $status ".Response::$statusTexts[$status]."\r\n".$response->headers."\r\n".$body;
    if ($profile) $serialized = hrtime(true);
    while ($bytes !== '') {
        $n = fwrite(STDOUT, $bytes);
        if (!$n) throw new RuntimeException("Write failure at $i");
        $bytes = substr($bytes, $n);
    }
    if ($profile && $i >= 24) {
        $written = hrtime(true);
        $times['wait_line'][] = $received - $before;
        $times['parse'][] = $parsed - $received;
        $times['create'][] = $created - $parsed;
        $times['handle'][] = $handled - $created;
        $times['terminate'][] = $terminated - $handled;
        $times['reset'][] = $reset - $terminated;
        $times['serialize'][] = $serialized - $reset;
        $times['write'][] = $written - $serialized;
        $times['active'][] = $written - $received;
    }
}
if ($profile) fwrite(STDERR, json_encode($times, JSON_THROW_ON_ERROR));

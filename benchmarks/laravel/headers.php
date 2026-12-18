<?php
// Isolate request creation and header serialization from the socket and kernel.
declare(strict_types=1);

use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Cookie;
use Symfony\Component\HttpFoundation\ResponseHeaderBag;

require $argv[1].'/vendor/autoload.php';
$n = (int) $argv[2];
$server = ['HTTP_HOST' => 'localhost', 'HTTP_ACCEPT' => 'application/json'];
$cookies = ['XSRF-TOKEN' => str_repeat('x', 320), 'laravel-session' => str_repeat('s', 320)];
$bag = new ResponseHeaderBag([
    'Date' => 'Thu, 01 Jan 1970 00:00:00 GMT', 'Content-Type' => 'application/json',
    'Cache-Control' => 'no-cache, private', 'Content-Length' => '31',
]);
foreach ($cookies as $name => $value) {
    $bag->setCookie(new Cookie($name, $value, 0, '/', null, false, $name === 'laravel-session'));
}
$wire = (string) $bag;
$expected = Request::create('/quote', cookies: $cookies, server: $server)->headers->all();
$start = hrtime(true);
for ($i = 0; $i < $n; ++$i) {
    $request = Request::create('/quote', cookies: $cookies, server: $server);
}
$created = hrtime(true);
for ($i = 0; $i < $n; ++$i) {
    $frame = (string) $bag;
}
$end = hrtime(true);
if ($request->headers->all() !== $expected || $request->cookies->all() !== $cookies || $frame !== $wire) {
    throw new RuntimeException('Request or headers changed');
}
echo json_encode(['create' => $created - $start, 'serialize' => $end - $created,
    'digest' => hash('sha256', serialize([$expected, $frame]))], JSON_THROW_ON_ERROR), PHP_EOL;

<?php
declare(strict_types=1);

use GuzzleHttp\Psr7\Message;

require __DIR__.'/vendor/autoload.php';

class RequestLimits
{
    public function remaining(int $limit, string $target): int
    {
        return $limit - strlen($target);
    }
}

$limits = new RequestLimits();
$reserved = 8;
$available = static fn(int $remaining): int => $remaining - $reserved;
$space = [];
foreach (['OPTIONS *', 'CONNECT example.test:443', 'GET /orders'] as $line) {
    $request = Message::parseRequest($line." HTTP/1.1\r\nHost: example.test\r\n\r\n");
    $target = $request->getRequestTarget();
    $space[$request->getMethod()] = $available($limits->remaining(64, $target));
}
if ($space !== ['OPTIONS' => 55, 'CONNECT' => 40, 'GET' => 49]) {
    throw new RuntimeException('Request targets changed');
}
echo json_encode($space, JSON_THROW_ON_ERROR), "\n";

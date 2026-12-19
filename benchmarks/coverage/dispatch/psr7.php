<?php
declare(strict_types=1);

use GuzzleHttp\Psr7\Message;
use GuzzleHttp\Psr7\Response;
use Psr\Http\Message\RequestInterface;

require __DIR__.'/vendor/autoload.php';

$passes = (int) ($argv[1] ?? 1);
if ($argc > 2 || $passes < 1 || ($argc === 2 && (string) $passes !== $argv[1])) {
    fwrite(STDERR, "Usage: main.php [positive-count]\n");
    exit(2);
}
$warmup = $argc === 2 ? 5 : 0;

function isPublicExport(string $path): bool
{
    return str_starts_with($path, '/exports/') && !str_contains($path, '/private/');
}

function remainingBytes(string $body, int $offset): int
{
    return strlen($body) - $offset;
}

function serveExport(RequestInterface $request, array $exports): Response
{
    $path = $request->getUri()->getPath();
    if (!isPublicExport($path) || !isset($exports[$path])) {
        return new Response(404);
    }

    $body = $exports[$path];
    $headers = ['Content-Type' => 'text/csv'];
    // Support open-ended resume requests. Send the full file for other ranges.
    if (!preg_match('/^bytes=(\d+)-$/D', $request->getHeaderLine('Range'), $matches)) {
        return new Response(200, $headers, $body);
    }

    $start = (int) $matches[1];
    $length = remainingBytes($body, $start);
    $size = strlen($body);
    if ($length <= 0) {
        return new Response(416, ['Content-Range' => "bytes */$size"]);
    }
    $headers['Content-Length'] = (string) $length;
    $headers['Content-Range'] = sprintf('bytes %d-%d/%d', $start, $size - 1, $size);
    return new Response(206, $headers, substr($body, $start));
}

$exports = [
    '/exports/orders.csv' => "id,qty\n42,3\n",
    '/exports/private/costs.csv' => "id,cost\n42,45\n",
];

for ($i = -$warmup; $i < $passes; ++$i) {
    if ($warmup && $i === 0) {
        $started = hrtime(true);
    }
    $request = Message::parseRequest(
        "GET /exports/orders.csv?v=2 HTTP/1.1\r\nHost: shop.test\r\nRange: bytes=7-\r\n\r\n"
    );
    $private = $request->withUri($request->getUri()->withPath('/exports/private/costs.csv'));
    if (serveExport($private, $exports)->getStatusCode() !== 404) {
        throw new RuntimeException('Private export was visible');
    }

    $response = serveExport($request, $exports);
    $expected = "HTTP/1.1 206 Partial Content\r\nContent-Type: text/csv\r\n"
        ."Content-Length: 5\r\nContent-Range: bytes 7-11/12\r\n\r\n42,3\n";
    if (Message::toString($response) !== $expected) {
        throw new RuntimeException('Unexpected download: '.Message::toString($response));
    }
}
if ($warmup) {
    fwrite(STDERR, (hrtime(true) - $started)."\n");
}
echo $response->getStatusCode(), ' ', $response->getHeaderLine('Content-Range'), "\n", $response->getBody();

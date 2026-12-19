<?php

declare(strict_types=1);

// Usage: main.php METHOD URI [COUNT]
// Handles COUNT in-memory requests through the HTTP kernel in one process and
// prints the last normalized response. Every response must match the first.
// With APP_BASELINE_SAMPLES set, writes the latency in nanoseconds of every
// request after the first, one per line, to that file.

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Configuration\Exceptions;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

require __DIR__.'/vendor/autoload.php';

$count = filter_var($argv[3] ?? 1, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
if ($argc < 3 || $argc > 4 || !$count) {
    fwrite(STDERR, "Usage: main.php METHOD URI [COUNT]\n");
    exit(64);
}

$app = Application::configure(basePath: __DIR__)
    ->withRouting(using: static function (): void {
        require __DIR__.'/routes/halls.php';
    })
    ->withMiddleware()
    ->withExceptions(static function (Exceptions $exceptions): void {
        $exceptions->dontReport(DomainException::class);
        $exceptions->render(static fn (DomainException $e) => response()->json(['error' => $e->getMessage()], 409));
    })->create();

$kernel = $app->make(Kernel::class);

function normalize(Response $response): string
{
    $headers = $response->headers->all();
    unset($headers['date']);
    ksort($headers);
    $text = $response->getStatusCode()."\n";
    foreach ($headers as $name => $values) {
        foreach ($values as $value) {
            $text .= $name.': '.$value."\n";
        }
    }
    return $text."\n".rtrim((string) $response->getContent())."\n";
}

$samples = [];
$first = null;
for ($i = 0; $i < $count; ++$i) {
    $started = hrtime(true);
    $request = Request::create($argv[2], $argv[1], server: ['HTTP_ACCEPT' => 'application/json']);
    $response = $kernel->handle($request);
    $kernel->terminate($request, $response);
    $elapsed = hrtime(true) - $started;
    $text = normalize($response);
    if ($first === null) {
        $first = $text;
    } else {
        $samples[] = $elapsed;
        if ($text !== $first) {
            fwrite(STDERR, "Response $i differs from the first response\n");
            exit(70);
        }
    }
}

$path = getenv('APP_BASELINE_SAMPLES');
if ($path !== false && $path !== '' && file_put_contents($path, implode("\n", $samples)."\n") === false) {
    exit(71);
}
echo $first;

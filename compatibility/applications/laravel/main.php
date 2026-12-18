<?php

declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Configuration\Exceptions;
use Illuminate\Http\Request;
use Symfony\Component\Console\Input\ArgvInput;

require __DIR__.'/vendor/autoload.php';

$app = Application::configure(basePath: __DIR__)
    ->withRouting(
        using: static function (): void {
            require __DIR__.'/routes/halls.php';
        },
        commands: __DIR__.'/routes/console.php',
    )
    ->withMiddleware()
    ->withExceptions(static function (Exceptions $exceptions): void {
        $exceptions->dontReport(DomainException::class);
        $exceptions->render(static fn (DomainException $e) => response()->json(['error' => $e->getMessage()], 409));
    })->create();

if ($argv[1] !== 'http') {
    exit($app->handleCommand(new ArgvInput()));
}

$kernel = $app->make(Kernel::class);
$request = Request::create($argv[3], $argv[2], server: ['HTTP_ACCEPT' => 'application/json']);
$response = $kernel->handle($request);
$kernel->terminate($request, $response);
echo $response->getStatusCode(), ' ', $response->headers->get('Content-Type'), "\n";
echo rtrim($response->getContent()), "\n";

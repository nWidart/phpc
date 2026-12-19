<?php

declare(strict_types=1);

// Usage: main.php METHOD URI [COUNT]
// Handles COUNT in-memory requests through Symfony HttpKernel and Routing in
// one process and prints the last normalized response. Every response must
// match the first. With APP_BASELINE_SAMPLES set, writes the latency in
// nanoseconds of every request after the first, one per line, to that file.

use App\SeatPlan;
use Symfony\Component\EventDispatcher\EventDispatcher;
use Symfony\Component\HttpFoundation\JsonResponse;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\HttpKernel\Controller\ArgumentResolver;
use Symfony\Component\HttpKernel\Controller\ControllerResolver;
use Symfony\Component\HttpKernel\Event\ExceptionEvent;
use Symfony\Component\HttpKernel\EventListener\RouterListener;
use Symfony\Component\HttpKernel\Exception\HttpExceptionInterface;
use Symfony\Component\HttpKernel\HttpKernel;
use Symfony\Component\HttpKernel\KernelEvents;
use Symfony\Component\Routing\Matcher\UrlMatcher;
use Symfony\Component\Routing\RequestContext;
use Symfony\Component\Routing\Route;
use Symfony\Component\Routing\RouteCollection;

require __DIR__.'/vendor/autoload.php';

$count = filter_var($argv[3] ?? 1, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
if ($argc < 3 || $argc > 4 || !$count) {
    fwrite(STDERR, "Usage: main.php METHOD URI [COUNT]\n");
    exit(64);
}

$hall = require __DIR__.'/config/hall.php';
$plan = new SeatPlan();
$routes = new RouteCollection();
$routes->add('hall', new Route('/halls/{id}', [
    '_controller' => static function (Request $request, string $id) use ($plan, $hall): Response {
        $total = $plan->capacity($hall['rows'], $hall['width']);
        if ($id === '0') {
            throw new DomainException('closed');
        }
        return new JsonResponse(['id' => $id, 'label' => $hall['label'], 'total' => $total]);
    },
], ['id' => '\d+'], methods: ['GET', 'HEAD']));

$requests = new RequestStack();
$dispatcher = new EventDispatcher();
$dispatcher->addSubscriber(new RouterListener(new UrlMatcher($routes, new RequestContext()), $requests));
$dispatcher->addListener(KernelEvents::EXCEPTION, static function (ExceptionEvent $event): void {
    $error = $event->getThrowable();
    if ($error instanceof DomainException) {
        $event->setResponse(new JsonResponse(['error' => $error->getMessage()], 409));
    } elseif ($error instanceof HttpExceptionInterface) {
        $event->setResponse(new JsonResponse(['message' => $error->getMessage()], $error->getStatusCode(), $error->getHeaders()));
    }
});
$kernel = new HttpKernel($dispatcher, new ControllerResolver(), $requests, new ArgumentResolver());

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

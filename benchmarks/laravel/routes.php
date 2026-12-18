<?php
// Test-only Laravel entry. Each cycle includes a successful request after
// an enum failure on the same Route instance, with different bound values.
declare(strict_types=1);

use Illuminate\Contracts\Debug\ExceptionHandler;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Routing\Exceptions\BackedEnumCaseNotFoundException;
use Symfony\Component\HttpKernel\Exception\MethodNotAllowedHttpException;
use Symfony\Component\HttpKernel\Exception\NotFoundHttpException;

enum Region: string {
    case East = 'east';
    case West = 'west';
}

define('LARAVEL_START', microtime(true));
[, $root, $mode, $size, $cycles] = $argv;
if ($root === '--embedded') {
    $root = __DIR__;
}
require $root.'/vendor/autoload.php';
$app = require $root.'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$kernel->bootstrap();
$router = $app['router'];
$router->bind('sku', static fn (string $sku) => 'ID-'.$sku);
for ($i = 0; $i < (int) $size; ++$i) {
    $router->get("catalog/$i".($i % 2 ? '/{id}' : ''), static fn () => abort(500))->middleware('web');
}
$router->get('catalog/status', static fn () => ['status' => 'ok'])->middleware('web');
$router->get('items/{region}/{sku}', static fn (Region $region, string $sku) =>
    ['region' => $region->value, 'sku' => $sku])->whereNumber('sku')->middleware('web');
$router->post('submit', static fn () => abort(500))->middleware('web');
if (($argv[5] ?? "live") === "compiled") {
    $router->setCompiledRoutes($router->getRoutes()->compile());
}
$cases = [
    'early' => ['/quote', 200, ['currency' => 'EUR', 'total' => 3699]],
    'static' => ['/catalog/status', 200, ['status' => 'ok']],
    'bound' => ['/items/east/7', 200, ['region' => 'east', 'sku' => 'ID-7']],
    'enum' => ['/items/north/8', 404, ['message' => 'Case [north] not found on Backed Enum [Region].']],
    'recover' => ['/items/west/0', 200, ['region' => 'west', 'sku' => 'ID-0']],
    'missing' => ['/absent', 404, ['message' => 'The route absent could not be found.']],
    'method' => ['/submit', 405, ['message' => 'The GET method is not supported for route submit. Supported methods: POST.']],
];
$times = [];
$server = ['HTTP_HOST' => 'localhost', 'HTTP_ACCEPT' => 'application/json'];
// Diagnostic calls are separate from kernel and socket timing. match()
// includes bind(), plus alternate verb checks and throwing on a miss.
if ($mode === 'profile') {
    $handler = $app->make(ExceptionHandler::class);
    $routes = $router->getRoutes();
    for ($i = -1; $i < (int) $cycles; ++$i) {
        foreach ($cases as $name => [$path, $status, $expected]) {
            $request = Request::create($path, 'GET', server: $server);
            $app->instance('request', $request);
            $phase = 'match';
            $sample = [];
            $start = hrtime(true);
            try {
                $route = $routes->match($request);
                $sample['match'] = hrtime(true) - $start;
                $request->setRouteResolver(fn () => $route);
                $start = hrtime(true);
                $route->bind($request);
                $sample['bind'] = hrtime(true) - $start;
                $phase = 'substitute';
                $start = hrtime(true);
                $router->substituteBindings($route);
                $router->substituteImplicitBindings($route);
                $sample[$phase] = hrtime(true) - $start;
                if ($status !== 200 || (isset($expected['sku']) && ($route->parameter('sku') !== $expected['sku']
                    || $route->parameter('region')->value !== $expected['region']))) {
                    throw new RuntimeException("Unexpected bindings at $name");
                }
            } catch (NotFoundHttpException|MethodNotAllowedHttpException|BackedEnumCaseNotFoundException $e) {
                $sample[$phase] = hrtime(true) - $start;
                $start = hrtime(true);
                $handler->report($e);
                $response = $handler->render($request, $e);
                $sample['exception'] = hrtime(true) - $start;
                if ($response->getStatusCode() !== $status || json_decode($response->getContent(), true) !== $expected) {
                    throw new RuntimeException("Unexpected error at $name");
                }
            }
            if ($i >= 0) {
                foreach ($sample as $key => $ns) {
                    $times[$name][$key][] = $ns;
                }
            }
        }
    }
    echo json_encode($times, JSON_THROW_ON_ERROR), PHP_EOL;
    exit;
}
for ($i = -1; $i < (int) $cycles; ++$i) {
    foreach ($cases as $name => [$path, $status, $expected]) {
        if ($mode === 'tcp') {
            foreach (["GET $path HTTP/1.1", 'Host: localhost', 'Accept: application/json', ''] as $line) {
                if (fgets(STDIN, 128) !== $line."\r\n") {
                    throw new RuntimeException("Invalid request at $name");
                }
            }
        }
        $start = hrtime(true);
        $request = Request::create($path, 'GET', server: $server);
        $response = $kernel->handle($request);
        $kernel->terminate($request, $response);
        if ($request->hasSession()) {
            $request->session()->flush();
        }
        $elapsed = hrtime(true) - $start;
        $body = $response->getContent();
        if ($response->getStatusCode() !== $status || json_decode($body, true, flags: JSON_THROW_ON_ERROR) !== $expected
            || $response->headers->get('Allow') !== ($status === 405 ? 'POST' : null)) {
            throw new RuntimeException("Wrong $name response: ".$response->getStatusCode().' '.substr($body, 0, 200));
        }
        if ($mode === 'tcp') {
            $response->headers->set('Content-Length', (string) strlen($body));
            $data = "HTTP/1.1 $status ".Symfony\Component\HttpFoundation\Response::$statusTexts[$status]."\r\n"
                .$response->headers."\r\n".$body;
            if (fwrite(STDOUT, $data) !== strlen($data)) {
                throw new RuntimeException('Partial response');
            }
        } elseif ($i >= 0) {
            $times[$name][] = $elapsed;
        }
    }
}
if ($mode !== 'tcp') {
    echo json_encode($times, JSON_THROW_ON_ERROR), PHP_EOL;
}

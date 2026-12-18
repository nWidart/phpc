<?php
// Compare stdout under stock and staged Laravel with separate private state.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Foundation\Application;
use Illuminate\Http\Request;
use Illuminate\Routing\Matching\ValidatorInterface;
use Illuminate\Routing\Route;
use Illuminate\Routing\RouteCollection;
use Illuminate\Routing\RouteCollectionInterface;
use Symfony\Component\HttpKernel\Exception\MethodNotAllowedHttpException;
use Symfony\Component\HttpKernel\Exception\NotFoundHttpException;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_routes.php APP_ROOT\n");
    exit(2);
}

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';

function check(string $case, array $actual, array $expected): void {
    if ($actual !== $expected) {
        throw new AssertionError("$case failed");
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES), "\n";
}

function hit(RouteCollection $routes, string|Request $target, Route $expected, array $parameters = []): void {
    $request = is_string($target) ? Request::create($target) : $target;
    $case = $request->method().' '.$request->getUri().' -> '.($expected->getName() ?? $expected->uri());
    $route = $routes->match($request);
    if ($route !== $expected || $route->originalParameters() !== $parameters) {
        throw new AssertionError("$case wrong route or original parameters");
    }
    check($case, $route->parameters(), $parameters);
}

function miss(RouteCollectionInterface $routes, string $method, string $path, ?string $allow = null): void {
    $case = "$method $path";
    try {
        $routes->match(Request::create($path, $method));
        throw new AssertionError("$case unexpectedly matched");
    } catch (NotFoundHttpException|MethodNotAllowedHttpException $error) {
        check($case, [$error->getStatusCode(), $error->getHeaders()],
            $allow === null ? [404, []] : [405, ['Allow' => $allow]]);
    }
}

function checkQuote(RouteCollection $routes): void {
    $quote = $routes->get('GET')['quote'];
    hit($routes, '/quote', $quote);
    $quote->setParameter('stale', 'discard');
    hit($routes, '/qu%6Fte///?currency=EUR', $quote);

    // The collection still indexes this route under GET and HEAD. A direct
    // match checks the live methods, while the alternate verb scan skips them.
    $quote->methods = ['POST'];
    miss($routes, 'GET', '/quote', 'HEAD');
    $quote->methods = ['GET', 'HEAD'];
    $quote->compiled = (new Route('GET', 'price', fn () => null))->toSymfonyRoute()->compile();
    miss($routes, 'GET', '/quote');
    hit($routes, '/price', $quote);
}

function checkOrder(): void {
    $parameter = new Route('GET', 'items/{id}', fn () => null);
    $literal = new Route('GET', 'items/new', fn () => null);
    $routes = new RouteCollection();
    $routes->add($parameter);
    $routes->add($literal);
    hit($routes, '/items/new', $parameter, ['id' => 'new']);

    $routes = new RouteCollection();
    $first = $routes->add((new Route('GET', '{path}', fn () => null))->where('path', '.*')->fallback());
    $routes->add((new Route('GET', '{other}', fn () => null))->where('other', '.*')->fallback());
    $routes->add($literal);
    $routes->add($parameter);
    hit($routes, '/items/new', $literal);
    hit($routes, '/items/17', $parameter, ['id' => '17']);
    hit($routes, '/missing/page', $first, ['path' => 'missing/page']);

    $literal->setFallback(true);
    hit($routes, '/items/new', $parameter, ['id' => 'new']);
    $replacement = $routes->add((new Route('GET', 'items/new', fn () => null))->name('replacement'));
    hit($routes, '/items/new', $replacement);
    $added = $routes->add(new Route('GET', 'missing/page', fn () => null));
    hit($routes, '/missing/page', $added);
}

function checkPaths(): void {
    $routes = new RouteCollection();
    $root = $routes->add(new Route('GET', '/', fn () => null));
    $item = $routes->add((new Route('GET', 'items/{id}/{label?}', fn () => null))
        ->where('id', '[0-9]+')->defaults('label', 'none')->defaults('page', 1));
    $file = $routes->add((new Route('GET', 'files/{path}', fn () => null))->where('path', '.+'));

    hit($routes, '/', $root);
    $original = ['id' => '0', 'label' => 'a+b c', 'page' => 1];
    hit($routes, '/it%65ms/%30/a+b%20c///?page=2', $item, $original);
    $item->setParameter('id', 'resolved');
    check('after substitution', [$item->parameters(), $item->originalParameters()],
        [['id' => 'resolved', 'label' => 'a+b c', 'page' => 1], $original]);
    hit($routes, '/items/42/', $item, ['id' => '42', 'label' => 'none', 'page' => 1]);
    $item->defaults('label', 'changed');
    hit($routes, '/items/42/', $item, ['id' => '42', 'label' => 'changed', 'page' => 1]);
    miss($routes, 'GET', '/items/42a');
    miss($routes, 'GET', '/items/42/a%2Fb');
    hit($routes, '/files/a%2Fb%252Fc%2F/', $file, ['path' => 'a/b%2Fc/']);
}

function checkMethods(Application $app): void {
    $routes = new RouteCollection();
    $write = $routes->add(new Route(['POST', 'PATCH'], 'jobs/{id}', fn () => null));
    $read = $routes->add(new Route('GET', 'jobs/{id}', fn () => null));
    hit($routes, Request::create('/jobs/3', 'HEAD'), $read, ['id' => '3']);
    hit($routes, Request::create('/jobs/4', 'PATCH'), $write, ['id' => '4']);
    miss($routes, 'DELETE', '/jobs/5', 'GET, HEAD, POST, PATCH');
    miss($routes, 'OPTIONS', '/unknown');

    $request = Request::create('/jobs/6', 'OPTIONS');
    $options = $routes->match($request);
    $response = $options->setContainer($app)->run();
    check('automatic OPTIONS', [$options->methods(), $options->uri(), $options->parameters(),
        $response->getStatusCode(), $response->headers->get('Allow'), $response->getContent()],
        [['OPTIONS'], 'jobs/6', [], 200, 'GET,HEAD,POST,PATCH', '']);
    check('alternate verbs leave bindings intact', [$read->parameters(), $write->parameters()],
        [['id' => '3'], ['id' => '4']]);
    $explicit = $routes->add(new Route('OPTIONS', 'jobs/{id}', fn () => null));
    hit($routes, $request, $explicit, ['id' => '6']);
}

function checkDomain(): void {
    $routes = new RouteCollection();
    $plain = $routes->add(new Route('GET', 'docs/{id}', fn () => null));
    $tenant = $routes->add((new Route('GET', 'docs/{id}', ['uses' => fn () => null, 'https']))
        ->domain('{team}.example.test'));
    // Both routes match the first request. The later domain route takes priority.
    hit($routes, 'https://red.example.test/docs/7', $tenant, ['team' => 'red', 'id' => '7']);
    hit($routes, 'http://red.example.test/docs/7', $plain, ['id' => '7']);
    hit($routes, 'https://other.test/docs/7', $plain, ['id' => '7']);
    $http = $routes->add(new Route('GET', 'plain', ['uses' => fn () => null, 'http']));
    hit($routes, 'http://example.test/plain', $http);
    miss($routes, 'GET', 'https://example.test/plain');
}

final class RewrittenRequest extends Request {
    public function decodedPath() {
        return 'users/bound';
    }
}

function checkWarmScan(Application $app): void {
    $routes = new RouteCollection();
    for ($i = 0; $i < 10; ++$i) {
        $routes->add(new Route('GET', "other/$i", fn () => null));
    }
    $first = $routes->get('GET')['other/0'];
    $last = $routes->add(new Route('GET', 'hot/{item}', fn () => null));
    hit($routes, '/hot/1', $last, ['item' => '1']);
    hit($routes, '/h%6Ft/%30///', $last, ['item' => '0']);
    miss($routes, 'GET', '/hot/1%2F2');
    $first->compiled = $last->compiled;
    hit($routes, '/hot/2', $first);
    $first->compiled = null;
    hit($routes, '/hot/3', $last, ['item' => '3']);

    // Replacing or reordering validators must take effect before any filtering.
    $validators = Route::$validators;
    try {
        Route::$validators = [new class implements ValidatorInterface {
            public function matches(Route $route, Request $request) { return true; }
        }];
        hit($routes, '/hot/4', $first);
        Route::$validators = [$validators[0], new class implements ValidatorInterface {
            public function matches(Route $route, Request $request) {
                Route::$validators = [];
                return false;
            }
        }];
        // The second validator changes the rules for the rest of the same search.
        hit($routes, '/other/0', $routes->get('GET')['other/1']);
    } finally {
        Route::$validators = $validators;
    }
    $compiled = $routes->toCompiledRouteCollection($app['router'], $app);
    miss($compiled, 'DELETE', '/hot/7', 'GET, HEAD');
    miss($compiled, 'DELETE', '/hot/8', 'GET, HEAD');
    $dynamic = $compiled->add(new Route('GET', 'hot/{item}', fn () => null));
    check('dynamic precedence', [$compiled->get('GET')['hot/{item}'] === $dynamic], [true]);
    $compiled->getByName($first->getName())->setUri('renamed');
    check('live compiled key', [isset($compiled->get('GET')['renamed']), isset($compiled->get('GET')['other/0'])],
        [true, false]);
}

function checkOverrides(): void {
    $routes = new RouteCollection();
    $user = $routes->add(new Route('GET', 'users/{id}', fn () => null));
    hit($routes, '/users/12', $user, ['id' => '12']);
    // URI validation reads getPathInfo(), but binding uses decodedPath().
    hit($routes, RewrittenRequest::create('/users/12'), $user, ['id' => 'bound']);

    $validators = Route::getValidators();
    try {
        Route::$validators[] = new class implements ValidatorInterface {
            public function matches(Route $route, Request $request) {
                return false;
            }
        };
        miss($routes, 'GET', '/users/12');
    } finally {
        Route::$validators = $validators;
    }
    hit($routes, '/users/12', $user, ['id' => '12']);

    // Replace the compiled matcher without changing the registered URI.
    $user->compiled = (new Route('GET', 'members/{id}', fn () => null))->toSymfonyRoute()->compile();
    miss($routes, 'GET', '/users/12');
    hit($routes, '/members/34', $user, ['id' => '34']);
    $user->compiled = null;
    hit($routes, '/users/12', $user, ['id' => '12']);

    $custom = $routes->add(new class('GET', 'private', fn () => null) extends Route {
        public bool $enabled = true;

        public function matches(Request $request, $includingMethod = true) {
            return $this->enabled && parent::matches($request, $includingMethod);
        }
    });
    hit($routes, '/private', $custom);
    $custom->enabled = false;
    miss($routes, 'GET', '/private');
}

try {
    $app = require $argv[1].'/bootstrap/app.php';
    $kernel = $app->make(Kernel::class);
    $app->instance('request', Request::create('/'));
    $kernel->bootstrap();
    checkQuote($app['router']->getRoutes());
    checkOrder();
    checkPaths();
    checkMethods($app);
    checkDomain();
    checkOverrides();
    checkWarmScan($app);
} catch (Throwable $error) {
    // Framework messages and stack traces may include secrets.
    $detail = $error instanceof AssertionError && $error->getFile() === __FILE__
        ? $error->getMessage() : $error::class.' at '.basename($error->getFile()).':'.$error->getLine();
    fwrite(STDERR, $detail."\n");
    exit(1);
}

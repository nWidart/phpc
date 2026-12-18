<?php
// Compare stdout under stock and staged Laravel with separate private state.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\ModelNotFoundException;
use Illuminate\Http\Request;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_failures.php APP_ROOT\n");
    exit(2);
}

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';

enum Edition: string {
    case Draft = 'draft';
    case Live = 'live';
}

final class Observe {
    public static array $events = [];

    public function handle(Request $request, Closure $next) {
        $response = $next($request);
        self::$events[] = 'returned '.$response->getStatusCode();
        return $response;
    }
}

final class Article extends Model {
    // Exercise implicit model resolution without a database.
    public function resolveRouteBinding($value, $field = null) {
        Observe::$events[] = "lookup $value";
        return $value === 'gone' ? null : $this->setRawAttributes(['slug' => $value]);
    }
}

final class LockedArticle extends RuntimeException {
    public function report(): void {
        Observe::$events[] = 'report';
    }

    public function render(Request $request) {
        Observe::$events[] = 'render';
        return response()->json(['locked' => $request->route('article')->slug, 'tag' => $request->route('tag')], 409);
    }
}

function check(Kernel $kernel, string $path, int $status, array $body, array $events,
    string $method = 'GET', ?string $allow = null): void {
    Observe::$events = [];
    $request = Request::create($path, $method, server: ['HTTP_ACCEPT' => 'application/json']);
    $response = $kernel->handle($request);
    $kernel->terminate($request, $response);
    if ($request->hasSession()) {
        $request->session()->flush();
    }
    $actual = [
        $response->getStatusCode(), json_decode($response->getContent(), true, flags: JSON_THROW_ON_ERROR),
        $response->headers->get('Allow'), Observe::$events,
    ];
    if ($actual !== [$status, $body, $allow, $events]) {
        throw new AssertionError("$method $path failed");
    }
    echo "$method $path ", json_encode($actual, JSON_THROW_ON_ERROR), "\n";
}

try {
    $app = require $argv[1].'/bootstrap/app.php';
    $kernel = $app->make(Kernel::class);
    $app->instance('request', Request::create('/'));
    $kernel->bootstrap();
    $app['config']->set('app.debug', false);
    $router = $app['router'];
    // Keep the tested handlers behind a warm prefix, including on the
    // request immediately after a failed action.
    for ($i = 0; $i < 8; ++$i) {
        $router->get("unused/$i", static fn () => abort(500));
    }
    $router->bind('site', function (string $site) {
        Observe::$events[] = "bind $site";
        if ($site === 'blocked') {
            abort(403, 'Site blocked');
        }
        return strtoupper($site);
    });
    $show = function (string $site, Edition $edition, Article $article, ?string $tag = null) {
        Observe::$events[] = 'show';
        if ($article->slug === 'locked') {
            throw new LockedArticle();
        }
        return ['site' => $site, 'edition' => $edition->value, 'slug' => $article->slug, 'tag' => $tag];
    };
    $router->get('/read/{site}/{edition}/{article}/{tag?}', $show)->middleware([Observe::class, 'web']);
    $router->get('/archive/{site}/{edition}/{article}', $show)->middleware([Observe::class, 'web'])
        ->missing(function (Request $request, ModelNotFoundException $error) {
            Observe::$events[] = 'missing';
            return response()->json(['site' => $request->route('site'), 'ids' => $error->getIds()], 410);
        });

    // A failed binding must stop later lookups and dispatch. The outer
    // middleware still sees the rendered response on the way back out.
    check($kernel, '/read/a/live/first/news', 200, [
        'site' => 'A', 'edition' => 'live', 'slug' => 'first', 'tag' => 'news',
    ], ['bind a', 'lookup first', 'show', 'returned 200']);
    check($kernel, '/read/blocked/draft/second', 403, ['message' => 'Site blocked'],
        ['bind blocked', 'returned 403']);
    check($kernel, '/read/b/bad/third', 404, ['message' => 'Case [bad] not found on Backed Enum [Edition].'],
        ['bind b', 'returned 404']);
    check($kernel, '/read/c/live/gone', 404, ['message' => 'No query results for model [Article] gone'],
        ['bind c', 'lookup gone', 'returned 404']);
    check($kernel, '/archive/d/draft/gone', 410, ['site' => 'D', 'ids' => ['gone']],
        ['bind d', 'lookup gone', 'missing', 'returned 410']);
    check($kernel, '/read/e/draft/locked/private', 409, ['locked' => 'locked', 'tag' => 'private'],
        ['bind e', 'lookup locked', 'show', 'report', 'render', 'returned 409']);
    check($kernel, '/unknown', 404, ['message' => 'The route unknown could not be found.'], []);
    check($kernel, '/read/f/live/post', 405, [
        'message' => 'The POST method is not supported for route read/f/live/post. Supported methods: GET, HEAD.',
    ], [], 'POST', 'GET, HEAD');
    // Reuse the read route without the optional tag from the failed action.
    check($kernel, '/read/g/draft/last', 200, [
        'site' => 'G', 'edition' => 'draft', 'slug' => 'last', 'tag' => null,
    ], ['bind g', 'lookup last', 'show', 'returned 200']);
} catch (Throwable $error) {
    // Framework messages and stack traces may include secrets.
    $detail = $error instanceof AssertionError && $error->getFile() === __FILE__
        ? $error->getMessage() : $error::class.' at '.basename($error->getFile()).':'.$error->getLine();
    fwrite(STDERR, $detail."\n");
    exit(1);
}

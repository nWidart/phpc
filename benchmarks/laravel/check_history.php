<?php
// Compare stdout under stock and staged Laravel with private PHPC_STATE_DIR and APP_KEY.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Routing\Route;
use Illuminate\Session\ArraySessionHandler;
use Illuminate\Session\Middleware\StartSession;
use Illuminate\Session\Store;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php check_history.php APP_ROOT\n");
    exit(2);
}

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$app->instance('request', Request::create('/quote'));
$app->make(Kernel::class)->bootstrap();
$start = $app->make(StartSession::class);
$record = (new ReflectionMethod($start, 'storeCurrentUrl'))->getClosure($start);

function visit(string $uri, ?string $name = 'quote.show', string $method = 'GET', array $server = []): Request
{
    $request = Request::create($uri, $method, server: $server);
    $route = new Route($method, $request->path(), fn () => 'ok');
    if ($name !== null) {
        $route->name($name);
    }
    $request->setRouteResolver(fn () => $route);
    return $request;
}

function history(string $case, Store $store): void
{
    // Only synthetic attributes are installed. Never start a session or emit its ID.
    $values = [$store->previousUrl(), $store->previousRoute(), $store->all()];
    echo $case, ' ', json_encode($values, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES), "\n";
}

$store = new Store('test', new ArraySessionHandler(1));
history('empty', $store);
foreach ([
    'first' => visit('/quote', null),
    'repeat' => visit('/quote', null),
    'named' => visit('/quote'),
    'renamed' => visit('/quote', 'quote.other'),
    'unnamed' => visit('/quote', null),
    'root' => visit('/', 'home'),
    'root-query' => visit('/?z=3&a=1', 'home'),
    'query' => visit('/quote?z=last&item[]=a+b&item[]=c%2Fd&z=2', '0'),
    'slash' => visit('/quote/', ''),
    'slash-query' => visit('https://shop.test:8443/a%20b/?x=1', 'shop.item'),
    'header-only' => visit('/attempt', server: ['HTTP_PRECOGNITION' => 'true']),
] as $case => $request) {
    $record($request, $store);
    history($case, $store);
}

$proxy = [
    'REMOTE_ADDR' => '192.0.2.1',
    'HTTP_X_FORWARDED_PROTO' => 'https',
    'HTTP_X_FORWARDED_HOST' => 'public.test',
    'HTTP_X_FORWARDED_PORT' => '9443',
    'HTTP_X_FORWARDED_PREFIX' => '/shop',
];
$mask = Request::HEADER_X_FORWARDED_PROTO | Request::HEADER_X_FORWARDED_HOST
    | Request::HEADER_X_FORWARDED_PORT | Request::HEADER_X_FORWARDED_PREFIX;
foreach (['untrusted' => [], 'trusted' => ['192.0.2.1']] as $case => $trusted) {
    Request::setTrustedProxies($trusted, $mask);
    $record(visit('http://internal.test/quote/?x=1', server: $proxy), $store);
    history($case, $store);
}
Request::setTrustedProxies([], 0);

// Each skipped request must preserve both fields, even when it has a named route.
$precognitive = visit('/check', 'check');
$precognitive->attributes->set('precognitive', true);
$prior = $store->all();
foreach ([
    'no-route' => Request::create('/missing'),
    'ajax' => visit('/ajax', 'ajax', server: ['HTTP_X_REQUESTED_WITH' => 'XMLHttpRequest']),
    'moz' => visit('/moz', 'moz', server: ['HTTP_X_MOZ' => 'Prefetch']),
    'purpose' => visit('/purpose', 'purpose', server: ['HTTP_PURPOSE' => 'PREFETCH']),
    'sec-purpose' => visit('/sec', 'sec', server: ['HTTP_SEC_PURPOSE' => 'prefetch;anonymous-client-ip']),
    'precognitive' => $precognitive,
    'post' => visit('/submit', 'submit', 'POST'),
    'head' => visit('/head', 'head', 'HEAD'),
] as $case => $request) {
    $record($request, $store);
    history($case, $store);
    if ($store->all() !== $prior) {
        throw new RuntimeException("Unexpected history write for $case");
    }
}

foreach ([
    'null' => ['_previous' => null],
    'scalar' => ['_previous' => 'bad'],
    'partial' => ['_previous' => ['route' => 'old', 'extra' => 42], 'keep' => true],
    'mixed' => ['_previous' => ['url' => ['bad'], 'route' => false, 0 => 'keep']],
    'literal' => ['_previous.url' => 'flat', '_previous.route' => 'flat.name',
        '_previous' => ['url' => 'nested', 'route' => 'nested.name']],
] as $case => $attributes) {
    $store = new Store('test', new ArraySessionHandler(1));
    // put() interprets dotted keys. Seed the raw representation a handler can load.
    (function () use ($attributes) { $this->attributes = $attributes; })->call($store);
    history("$case-before", $store);
    $record(visit('/quote'), $store);
    history("$case-after", $store);
}

$custom = new class('test', new ArraySessionHandler(1)) extends Store {
    public function setPreviousUrl($url) { parent::setPreviousUrl($url.'#custom'); }
    public function setPreviousRoute($route) { parent::setPreviousRoute('custom.'.$route); }
    public function put($key, $value = null) { parent::put('custom.'.$key, $value); }
    public function get($key, $default = null) { return parent::get('custom.'.$key, $default); }
};
$record(visit('/quote'), $custom);
history('custom', $custom);

// StartSession also accepts stores without setPreviousRoute().
$urlOnly = new class {
    public ?string $url = null;
    public function setPreviousUrl($url) { $this->url = $url; }
};
$record(visit('/quote'), $urlOnly);
echo 'url-only ', json_encode($urlOnly->url, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES), "\n";

<?php
// Run via session.py. Time the framework methods in place, keeping the route,
// middleware names and priorities intact for both dispatch and termination.
declare(strict_types=1);

use App\Http\Middleware\QuoteCurrency;
use Illuminate\Contracts\Cache\Factory;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Cookie\CookieValuePrefix;
use Illuminate\Cookie\Middleware\EncryptCookies;
use Illuminate\Foundation\Configuration\Middleware;
use Illuminate\Http\Request;
use Illuminate\Session\Middleware\StartSession;

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';

final class MeasuredSession extends StartSession
{
    public static array $ns = [];
    public bool $sweep;

    public function getSession($request)
    {
        $start = hrtime(true);
        $session = parent::getSession($request);
        self::$ns['get_session'] = hrtime(true) - $start;
        return $session;
    }

    protected function startSession($request, $session)
    {
        $start = hrtime(true);
        $store = parent::startSession($request, $session);
        self::$ns['start_session'] = hrtime(true) - $start;
        return $store;
    }

    protected function configHitsLottery(array $config)
    {
        return $this->sweep = parent::configHitsLottery($config);
    }

    protected function collectGarbage($session)
    {
        $start = hrtime(true);
        parent::collectGarbage($session);
        self::$ns['gc'] = hrtime(true) - $start;
    }

    protected function storeCurrentUrl($request, $session)
    {
        $start = hrtime(true);
        parent::storeCurrentUrl($request, $session);
        self::$ns['store_url'] = hrtime(true) - $start;
    }

    protected function getCookieExpirationDate()
    {
        $start = hrtime(true);
        $date = parent::getCookieExpirationDate();
        self::$ns['cookie_expiry'] = hrtime(true) - $start;
        return $date;
    }

    protected function addCookieToResponse($response, $session)
    {
        $start = hrtime(true);
        parent::addCookieToResponse($response, $session);
        self::$ns['session_cookie'] = hrtime(true) - $start;
    }

    protected function saveSession($request)
    {
        $start = hrtime(true);
        parent::saveSession($request);
        self::$ns['save_session'] = hrtime(true) - $start;
    }
}

final class MeasuredCookies extends EncryptCookies
{
    protected function decrypt($request)
    {
        $start = hrtime(true);
        $result = parent::decrypt($request);
        MeasuredSession::$ns['decrypt_cookies'] = hrtime(true) - $start;
        return $result;
    }

    protected function encrypt($response)
    {
        $start = hrtime(true);
        $result = parent::encrypt($response);
        MeasuredSession::$ns['encrypt_cookies'] = hrtime(true) - $start;
        return $result;
    }
}

$app = require $argv[1].'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$server = ['HTTP_ACCEPT' => 'application/json'];
$app->instance('request', Request::create('/quote', 'GET', server: $server));
$kernel->bootstrap();
$config = $app['config']['session'];
if ($app->version() !== '13.46.0' || $config['driver'] !== 'array'
    || $config['serialization'] !== 'json' || $config['lottery'] !== [2, 100]) {
    throw new RuntimeException('Expected Laravel 13.46.0 quote fixture with default array session settings');
}

$probe = new MeasuredSession($app['session'], fn () => $app->make(Factory::class));
$app->instance(StartSession::class, $probe);
$app->bind(EncryptCookies::class, MeasuredCookies::class);
$cipher = $app['encrypter'];
$count = (int) $argv[2];
$returning = $argv[3] === 'returning';
$jars = $identities = $ids = $tokens = $samples = [];

// Warm two independent clients and then exercise both reloads before timing.
for ($i = 0; $i < $count + 4; ++$i) {
    $client = $i % 2;
    $incoming = $returning ? ($jars[$client] ?? []) : [];
    MeasuredSession::$ns = [];
    $start = hrtime(true);
    $request = Request::create('/quote', 'GET', cookies: $incoming, server: $server);
    $created = hrtime(true);
    $response = $kernel->handle($request);
    $handled = hrtime(true);
    $kernel->terminate($request, $response);
    $terminated = hrtime(true);

    // Check saved JSON and both encrypted cookie values outside the timers.
    $session = $request->session();
    $id = $session->getId();
    $token = $session->token();
    $saved = json_decode($session->getHandler()->read($id), true, flags: JSON_THROW_ON_ERROR);
    if (!$response->isOk() || $response->getContent() !== '{"currency":"EUR","total":3699}'
        || $request->attributes->get('currency') !== 'EUR' || $session->isStarted()
        || strlen($id) !== 40 || !$token || ($saved['_token'] ?? null) !== $token
        || ($saved['_previous']['url'] ?? null) !== 'http://localhost/quote') {
        throw new RuntimeException("Invalid quote or saved session at request $i");
    }
    if ($i === 0) {
        $defaults = new Middleware();
        $route = $app['router']->gatherRouteMiddleware($request->route());
        if ($app->shouldSkipMiddleware() || $kernel->getGlobalMiddleware() !== $defaults->getGlobalMiddleware()
            || $route !== [...$defaults->getMiddlewareGroups()['web'], QuoteCurrency::class]) {
            throw new RuntimeException('Unexpected middleware stack');
        }
    }
    if ($incoming) {
        if ($identities[$client] !== [$id, $token] || $request->cookies->get('XSRF-TOKEN') !== $token) {
            throw new RuntimeException("Returning client lost its session at request $i");
        }
    } elseif (isset($ids[$id]) || isset($tokens[$token])) {
        throw new RuntimeException("Fresh client reused a session or token at request $i");
    }
    $ids[$id] = $tokens[$token] = true;
    $identities[$client] = [$id, $token];
    $expected = [$session->getName() => $id, 'XSRF-TOKEN' => $token];
    $jars[$client] = [];
    foreach ($response->headers->getCookies() as $cookie) {
        $name = $cookie->getName();
        $value = $cookie->getValue();
        if (!isset($expected[$name]) || $cookie->isHttpOnly() !== ($name === $session->getName())
            || CookieValuePrefix::validate($name, $cipher->decryptString($value), $cipher->getAllKeys()) !== $expected[$name]) {
            throw new RuntimeException("Invalid cookie at request $i");
        }
        $jars[$client][$name] = $value;
        unset($expected[$name]);
    }
    if ($expected) {
        throw new RuntimeException("Missing cookie at request $i");
    }

    $beforeFlush = hrtime(true);
    if ($request->hasSession()) {
        $request->session()->flush();
    }
    $flush = hrtime(true) - $beforeFlush;
    if ($session->all() !== []) {
        throw new RuntimeException("Session attributes survived flush at request $i");
    }
    if ($i >= 4) {
        $samples[] = MeasuredSession::$ns + [
            'sweep' => $probe->sweep,
            'create' => $created - $start,
            'handle' => $handled - $created,
            'terminate' => $terminated - $handled,
            'flush' => $flush,
            'total' => $terminated - $start + $flush,
        ];
    }
}

echo json_encode(['php' => PHP_VERSION, 'laravel' => $app->version(), 'samples' => $samples],
    JSON_THROW_ON_ERROR), PHP_EOL;

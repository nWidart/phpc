<?php
// One disposable process per case. No incoming cookies, just like request.php.
declare(strict_types=1);

use App\Http\Middleware\QuoteCurrency;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Cookie\CookieValuePrefix;
use Illuminate\Cookie\Middleware\AddQueuedCookiesToResponse;
use Illuminate\Cookie\Middleware\EncryptCookies;
use Illuminate\Foundation\Configuration\Middleware;
use Illuminate\Foundation\Http\Middleware\PreventRequestForgery;
use Illuminate\Http\Request;
use Illuminate\Routing\Middleware\SubstituteBindings;
use Illuminate\Session\Middleware\StartSession;
use Illuminate\View\Middleware\ShareErrorsFromSession;

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$count = (int) $argv[2];
$mode = $argv[3];

// Configure before the first warm-up so even the stateless controls never
// inherit an error bag, session or queued cookies from a full request.
$app->instance('request', Request::create('/quote', 'GET', server: ['HTTP_ACCEPT' => 'application/json']));
$kernel->bootstrap();
$groups = $kernel->getMiddlewareGroups();
$web = [
    EncryptCookies::class, AddQueuedCookiesToResponse::class, StartSession::class,
    ShareErrorsFromSession::class, PreventRequestForgery::class, SubstituteBindings::class,
];
if ($app->version() !== '13.46.0' || $groups['web'] !== $web || $app['config']['session.driver'] !== 'array') {
    throw new RuntimeException('Expected the Laravel 13.46.0 quote fixture with default web group and array sessions');
}

final class SessionWithoutCookie extends StartSession
{
    protected function addCookieToResponse($response, $session)
    {
        // Keep the entire array session lifecycle except writing Set-Cookie.
    }
}

$selected = match ($mode) {
    'full', 'plaintext', 'no-xsrf-cookie' => $web,
    'no-encryption' => array_diff($web, [EncryptCookies::class]),
    'no-queue' => array_diff($web, [AddQueuedCookiesToResponse::class]),
    'no-errors' => array_diff($web, [ShareErrorsFromSession::class]),
    'no-forgery' => array_diff($web, [PreventRequestForgery::class]),
    'no-bindings' => array_diff($web, [SubstituteBindings::class]),
    'no-session-family' => array_diff($web, [
        StartSession::class, ShareErrorsFromSession::class, PreventRequestForgery::class,
    ]),
    'session-only' => [StartSession::class],
    'session-core' => [SessionWithoutCookie::class],
    'no-web' => [],
};
if ($selected !== $web) {
    $groups['web'] = array_values($selected);
    $kernel->setMiddlewareGroups($groups);
}
$sessionName = $app['config']['session.cookie'];
if ($mode === 'session-core') {
    // Match Laravel's singleton lifetime. The fixture never locks sessions.
    $app->singleton(SessionWithoutCookie::class, fn ($app) => new SessionWithoutCookie($app['session']));
} elseif ($mode === 'plaintext') {
    EncryptCookies::except([$sessionName, 'XSRF-TOKEN']);
} elseif ($mode === 'no-xsrf-cookie') {
    PreventRequestForgery::useOriginOnly();
}

$session = !in_array($mode, ['no-session-family', 'no-web'], true);
$encrypted = !in_array($mode, ['plaintext', 'no-encryption', 'session-only'], true);
$cookies = [];
if ($session && $mode !== 'session-core') {
    $cookies[$sessionName] = $encrypted ? 'encrypted' : 'plaintext';
    if (!in_array($mode, ['no-xsrf-cookie', 'no-forgery', 'session-only'], true)) {
        $cookies['XSRF-TOKEN'] = $cookies[$sessionName];
    }
}

$times = ['create' => 0, 'handle' => 0, 'terminate' => 0];
for ($i = 0; $i <= $count; ++$i) {
    $start = hrtime(true);
    if ($i > 0 && $session) {
        $request->session()->flush();
    }
    $request = Request::create('/quote', 'GET', server: ['HTTP_ACCEPT' => 'application/json']);
    $created = hrtime(true);
    $response = $kernel->handle($request);
    $handled = hrtime(true);
    $kernel->terminate($request, $response);
    $end = hrtime(true);
    if ($i > 0) {
        $times['create'] += $created - $start;
        $times['handle'] += $handled - $created;
        $times['terminate'] += $end - $handled;
    }

    if (!$response->isOk() || $response->getContent() !== '{"currency":"EUR","total":3699}'
        || $request->hasSession() !== $session || $request->attributes->get('currency') !== 'EUR') {
        throw new RuntimeException("Unexpected quote or session at request $i");
    }
    if ($i === 0 || $i === $count) {
        $global = $kernel->getGlobalMiddleware();
        $route = $app['router']->gatherRouteMiddleware($request->route());
        if ($app->shouldSkipMiddleware() || $global !== (new Middleware())->getGlobalMiddleware()
            || $route !== [...array_values($selected), QuoteCurrency::class]) {
            throw new RuntimeException("Unexpected stack at request $i: ".json_encode([$global, $route]));
        }
        if ($session && !$request->session()->getHandler()->read($request->session()->getId())) {
            throw new RuntimeException("Missing saved array session at request $i");
        }
    }

    // Validate the actual response, including Laravel's per-name prefix.
    // Never return the key, session ID or token in the diagnostic output.
    $remaining = $cookies;
    foreach ($response->headers->getCookies() as $cookie) {
        $name = $cookie->getName();
        if (!isset($remaining[$name]) || $cookie->isHttpOnly() !== ($name === $sessionName)) {
            throw new RuntimeException("Unexpected response cookie at request $i");
        }
        unset($remaining[$name]);
        $value = $cookie->getValue();
        if ($encrypted) {
            $cipher = $app['encrypter'];
            $value = CookieValuePrefix::validate($name, $cipher->decryptString($value), $cipher->getAllKeys());
        }
        $expected = $name === $sessionName ? $request->session()->getId() : $request->session()->token();
        if (!$expected || $value !== $expected) {
            throw new RuntimeException("Invalid $name at request $i");
        }
    }
    if ($remaining) {
        throw new RuntimeException("Missing response cookie at request $i");
    }
}
echo json_encode([
    'laravel' => $app->version(), 'php' => PHP_VERSION, 'global' => $global, 'route' => $route,
    'session' => $session, 'cookies' => (object) $cookies, 'phase_ns' => $times,
], JSON_THROW_ON_ERROR), PHP_EOL;

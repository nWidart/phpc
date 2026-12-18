<?php
// Compare live guard refreshes under stock and reusable Laravel with private state.
declare(strict_types=1);

use Illuminate\Auth\GenericUser;
use Illuminate\Auth\SessionGuard;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Request as SymfonyRequest;

if ($argc !== 2 || !getenv('APP_KEY') || !str_starts_with((string) getenv('PHPC_STATE_DIR'), '/')) {
    fwrite(STDERR, "Usage: PHPC_STATE_DIR=/private/path APP_KEY=... php -n check_guards.php APP_ROOT\n");
    exit(2);
}

function check(bool $ok, string $case): void
{
    if (!$ok) {
        fwrite(STDERR, "Guard check failed at $case\n");
        exit(1);
    }
}

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$app->instance('request', Request::create('/initial'));
$app->make(Kernel::class)->bootstrap();
$app['config']->set('auth.defaults.guard', 'web');
$app['config']->set('auth.guards.admin', $app['config']->get('auth.guards.web'));
$app['config']->set('auth.guards.custom', ['driver' => 'counted', 'provider' => 'users']);
$auth = app('auth');

final class CountedGuard extends SessionGuard
{
    public int $calls = 0;

    public function setRequest(SymfonyRequest $request)
    {
        ++$this->calls;
        return parent::setRequest($request);
    }
}

$auth->extend('counted', static function ($app, $name, $config) {
    $provider = $app['auth']->createUserProvider($config['provider']);
    $guard = new CountedGuard($name, $provider, $app['session.store'], $app['request']);
    $app->refresh('request', $guard, 'setRequest');
    return $guard;
});

// Keep every generation alive, including after both caches are cleared.
$guards = [];
$retain = static function (string $name) use ($auth, &$guards) {
    $guard = $auth->guard($name);
    $class = $name === 'custom' ? CountedGuard::class : SessionGuard::class;
    check($guard::class === $class && !in_array($guard, $guards, true), "$name fresh instance");
    check($guard->getRequest() === app('request'), "$name initial request");
    check($auth->guard($name) === $guard, "$name manager cache");
    $guards[] = $guard;
    return $guard;
};

// At each user callback only guards registered earlier should have advanced.
$events = [];
$previous = null;
$observe = static function (string $label) use ($app, &$guards, &$events, &$previous) {
    $prefix = count($guards);
    $app->rebinding('request', static function ($container, $request) use ($label, $prefix, &$guards, &$events, &$previous) {
        check($container === app() && $request === app('request'), "$label callback arguments");
        foreach ($guards as $i => $guard) {
            $expected = $i < $prefix ? $request : $previous;
            check($guard->getRequest() === $expected, "$label guard $i refresh order");
        }
        $events[] = $label;
    });
};

$rebind = static function (string $case, array $expected) use ($app, &$guards, &$events, &$previous) {
    $previous = app('request');
    $request = Request::create('/'.$case);
    $app->instance('request', $request);
    check($events === $expected, "$case callback order or count");
    foreach ($guards as $i => $guard) {
        check($guard->getRequest() === $request, "$case stale request on guard $i");
    }
    echo $case, ' guards=', count($guards), ' callbacks=', implode(',', $events), "\n";
    $events = [];
    $previous = null;
    return $request;
};

$observe('before');
$web = $retain('web');
check(app('auth.driver') === $web, 'initial driver');
$observe('web');
// Only the container holds this unrelated refresh target.
$target = new class($events) {
    public function __construct(private array &$events) {}
    public function setRequest(Request $request): void
    {
        check($request === app('request'), 'unrelated refresh argument');
        $this->events[] = 'target';
    }
};
check($app->refresh('request', $target, 'setRequest') === app('request'), 'refresh return value');
unset($target);
$admin = $retain('admin');
$observe('admin');
$custom = $retain('custom');
$observe('custom');
$first = ['before', 'web', 'target', 'admin', 'custom'];
$web->setUser(new GenericUser(['id' => 1]));
$admin->setUser(new GenericUser(['id' => 2]));
$request = $rebind('bound', $first);
check($request->user() === $web->getUser() && $request->user('admin') === $admin->getUser(), 'named users');

$auth->forgetGuards();
check(app('auth.driver') === $web && !$auth->hasResolvedGuards(), 'driver survives manager reset');
$rebind('forgotten', $first);
check(!$auth->hasResolvedGuards(), 'refresh resolved a forgotten guard');

$newAdmin = $retain('admin');
$observe('new-admin');
$newWeb = $retain('web');
$observe('new-web');
check($auth->guard() === $newWeb && app('auth.driver') === $web, 'independent caches');
check($newWeb->getUser() === null && $newAdmin->getUser() === null, 'fresh users');
$newCustom = $retain('custom');
$observe('new-custom');
$both = [...$first, 'new-admin', 'new-web', 'new-custom'];
$newWeb->setUser(new GenericUser(['id' => 3]));
$request = $rebind('recreated', $both);
check($request->user() === $newWeb->getUser(), 'request resolver used cached driver');
$app->forgetInstance('auth.driver');
check(app('auth.driver') === $newWeb, 'driver follows fresh default');

$auth->forgetGuards();
$app->forgetInstance('auth.driver');
$rebind('cleared', $both);
check(!$auth->hasResolvedGuards(), 'cleared manager repopulated');
$driver = app('auth.driver');
check($driver === $retain('web') && app('auth.driver') === $driver, 'driver first after full reset');
$observe('driver');
$rebind('driver-first', [...$both, 'driver']);
check($custom->calls === 5 && $newCustom->calls === 3, 'custom setRequest counts');
echo 'custom refreshes=', $custom->calls, ',', $newCustom->calls, "\n";

// Lifetime changes only for the opt-in build. Keep the same retained guards
// and registered callbacks alive throughout the collection test.
if (getenv('PHPC_CHECK_WEAK') === '1') {
    $property = new ReflectionProperty($app, 'reboundCallbacks');
    $size = static fn () => count($property->getValue($app)['request']);
    $initial = $size();
    $discarded = WeakReference::create($auth->guard('admin'));
    check($size() === $initial + 1 && $discarded->get() !== null, 'manager retains its guard');
    $auth->forgetGuards();
    gc_collect_cycles();
    check($discarded->get() === null, 'forgotten guard was retained');
    $rebind('pruned', [...$both, 'driver']);
    check($size() === $initial, 'only the expired registration should disappear');
    check($custom->calls === 6 && $newCustom->calls === 4, 'custom refresh after pruning');
}

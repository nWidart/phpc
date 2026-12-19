<?php

// Persistent phpc entry for a Laravel application. Copy it next to the front
// controller as public/worker.php and build it as the web entry:
//
//     phpc build --web --trust-laravel public/worker.php -o ../site
//
// It boots the application once, then handles each request exactly as
// public/index.php does through Application::handleRequest(). After each
// request it resets the framework state that belongs to one request. If a
// request changed state that this entry cannot reset, the entry finishes that
// response and ends the worker's lifecycle. The next request then boots the
// application again. A request is never handled twice.

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Foundation\Bootstrap\LoadConfiguration;
use Illuminate\Foundation\Vite;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Facade;
use Illuminate\Support\Once;

define('LARAVEL_START', microtime(true));

require __DIR__.'/../vendor/autoload.php';
$app = require_once __DIR__.'/../bootstrap/app.php';
$kernel = $app->make(Kernel::class);

// The stock front controller binds the request before it bootstraps. No
// request exists yet here, so give service providers a placeholder for
// app.url, as Octane does. Kernel::handle() replaces it for each request and
// the URL generator follows through its request rebinding.
$app->afterBootstrapping(LoadConfiguration::class, static function ($app): void {
    $app->instance('request', Request::create($app['config']->get('app.url') ?: 'http://localhost'));
});
// Register error handlers and the shutdown function now, not in the first
// request. Otherwise the worker sees changed handlers and retires.
$kernel->bootstrap();

// State as booted. Requests may change the view's shared data and the URL
// generator's forced root, scheme and default parameters. Both are restored.
$config = $app['config'];
$settings = $config->all();
$view = $app->bound('view') ? $app['view'] : null;
$shared = $view?->getShared();
$url = $app['url'];
$urlState = Closure::bind(static function ($url, ?array $state = null): array {
    if ($state !== null) {
        [$url->forcedRoot, $url->forceScheme] = $state;
        // A new route URL generator starts from the booted defaults.
        $url->routeGenerator = null;
        $url->defaults($state[2]);
    }
    return [$url->forcedRoot, $url->forceScheme, $url->getDefaultParameters()];
}, null, $url::class);
$booted = $urlState($url);
$restoreShared = $view ? Closure::bind(static function ($view, array $shared): void {
    $view->shared = $shared;
}, null, $view::class) : null;

$worker = new stdClass();
$worker->retire = false;

$handler = static function () use ($app, $kernel, $config, $settings, $view, $shared, $url, $urlState, $booted, $restoreShared, $worker): void {
    if (file_exists($maintenance = __DIR__.'/../storage/framework/maintenance.php')) {
        require $maintenance;
    }

    $request = Request::capture();
    $response = $kernel->handle($request)->send();
    $kernel->terminate($request, $response);
    unset($request, $response);

    // A fresh lifecycle would discard these. Restoring them could leave
    // objects that already read them inconsistent, so boot again instead:
    // configuration changed by the request, for example by App::setLocale()
    // or a non-default auth guard; a translator locale changed directly; and
    // a database transaction left open, which a fresh lifecycle rolls back.
    if ($app['config'] !== $config || $config->all() !== $settings
        || ($app->resolved('translator') && $app['translator']->getLocale() !== $config->get('app.locale'))
        || ($app->resolved('db') && array_filter($app['db']->getConnections(), static fn ($c) => $c->transactionLevel() > 0))) {
        $worker->retire = true;
        return;
    }

    try {
        // The shared session store merges the stored attributes into its
        // current ones when the next request starts it. Empty it and give it
        // a new ID, which also resets the database handler's existence flag.
        if ($app->resolved('session')) {
            foreach ($app['session']->getDrivers() as $store) {
                $store->flush();
                $store->migrate();
            }
        }
        // Guards cache the authenticated user and the request.
        if ($app->resolved('auth')) {
            $app['auth']->forgetGuards();
        }
        $app->forgetInstance('auth.driver');
        // Queued cookies would be added to the next response.
        if ($app->resolved('cookie')) {
            $app['cookie']->flushQueuedCookies();
        }
        // ShareErrorsFromSession shares one client's validation errors.
        if ($view) {
            $restoreShared($view, $shared);
        }
        // URL::defaults(), forceRootUrl() and forceScheme() during a request.
        if ($urlState($url) !== $booted) {
            $urlState($url, $booted);
        }
        // Preloaded assets become the next response's Link header.
        if ($app->resolved(Vite::class)) {
            $app[Vite::class]->flush();
        }
        // Array cache stores, such as the rate limiter's, start empty in a
        // fresh lifecycle.
        if ($app->resolved('cache')) {
            foreach ($config->get('cache.stores', []) as $name => $store) {
                if (($store['driver'] ?? null) === 'array') {
                    $app['cache']->store($name)->flush();
                }
            }
        }
        // A write makes later reads use the write connection ("sticky").
        if ($app->resolved('db')) {
            foreach ($app['db']->getConnections() as $connection) {
                $connection->forgetRecordModificationState();
            }
        }
        // once() results, scoped container instances such as the Context
        // repository, and facade instances resolved during the request.
        Once::flush();
        $app->forgetScopedInstances();
        Facade::clearResolvedInstances();
    } catch (Throwable $e) {
        error_log('phpc worker reset failed: '.$e::class);
        $worker->retire = true;
    }
};

// After a retirement the script ends. The response is already complete and
// the next request boots the application again.
while (phpc_handle_request($handler) && !$worker->retire) {
}

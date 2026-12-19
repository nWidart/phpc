<?php

// Persistent phpc entry for a Symfony Runtime application. Copy it next to
// the front controller as public/worker.php and build it as the web entry:
//
//     phpc build --web --composer public/worker.php -o ../site
//
// It boots the application once, exactly as vendor/autoload_runtime.php does
// for public/index.php, then lets the runtime handle each request. The kernel
// resets services tagged kernel.reset between requests. If composer.json sets
// extra.runtime options, add the same options to $options below.

use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpKernel\HttpKernelInterface;
use Symfony\Component\Runtime\Runner\Symfony\HttpKernelRunner;
use Symfony\Component\Runtime\SymfonyRuntime;

// Loading the class loader first makes autoload_runtime.php return early, so
// requiring the front controller only returns its application closure.
require_once dirname(__DIR__).'/vendor/autoload.php';
$app = require __DIR__.'/index.php';
if (!is_object($app)) {
    throw new TypeError('public/index.php must return the application closure');
}

// The runtime writes configuration into $_SERVER and $_ENV once. Replay
// those writes for every request, which starts from fresh superglobals.
$server = $_SERVER;
$env = $_ENV;
$options = ['project_dir' => dirname(__DIR__)];
if (is_string($_SERVER['APP_RUNTIME_OPTIONS'] ??= $_ENV['APP_RUNTIME_OPTIONS'] ?? [])) {
    $_SERVER['APP_RUNTIME_OPTIONS'] = json_decode($_SERVER['APP_RUNTIME_OPTIONS'], true, 512, JSON_THROW_ON_ERROR);
}
$_SERVER['APP_RUNTIME'] ??= $_ENV['APP_RUNTIME'] ?? SymfonyRuntime::class;
$runtime = new $_SERVER['APP_RUNTIME']($_SERVER['APP_RUNTIME_OPTIONS'] += $options);
[$app, $args] = $runtime->getResolver($app)->resolve();
$app = $app(...$args);
$changes = static function (array $before, array $after): array {
    $changed = $added = [];
    foreach ($after as $name => $value) {
        if (!array_key_exists($name, $before)) {
            $added[$name] = $value;
        } elseif ($before[$name] !== $value) {
            $changed[$name] = $value;
        }
    }
    return [$changed, $added];
};
$server = $changes($server, $_SERVER);
$env = $changes($env, $_ENV);
unset($changes, $args, $options);

$handler = static function () use ($runtime, $app, $server, $env): void {
    $_SERVER = array_replace($_SERVER, $server[0]) + $server[1];
    $_ENV = array_replace($_ENV, $env[0]) + $env[1];
    // SymfonyRuntime caches its first request, so build each HTTP runner
    // here. The debug flag only selects fastcgi_finish_request(), which this
    // server does not define. As in autoload_runtime.php, a nonzero status
    // ends the request with exit.
    $runner = $app instanceof HttpKernelInterface
        ? new HttpKernelRunner($app, Request::createFromGlobals())
        : $runtime->getRunner($app);
    $status = $runner->run();
    if ($status !== 0) {
        exit($status);
    }
};

// Native session storage sets these settings before it starts a session, and
// the shared file handler sets session.save_path once when it is created. The
// worker keeps the first value a request gives each one instead of retiring.
// Add any other option your framework.session configuration sets. Leave out
// cookie_secure when it is 'auto': only secure requests set it.
$sessionSettings = [
    'session.save_handler', 'session.save_path', 'session.cache_limiter', 'session.cache_expire',
    'session.use_cookies', 'session.lazy_write', 'session.use_strict_mode',
    'session.cookie_httponly', 'session.cookie_samesite',
];

while (phpc_handle_request($handler, $sessionSettings)) {
}

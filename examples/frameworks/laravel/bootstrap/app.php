<?php

declare(strict_types=1);

$state = getenv('PHPC_STATE_DIR');
if (!$state || !str_starts_with($state, '/')) {
    throw new RuntimeException('Set PHPC_STATE_DIR to an absolute, private directory outside the project.');
}

$views = $state.'/storage/framework/views';
if (!is_dir($views) && !mkdir($views, 0700, true) && !is_dir($views)) {
    throw new RuntimeException("Cannot create $views");
}

// Laravel resolves the package manifest while constructing the application.
foreach ([
    'LARAVEL_STORAGE_PATH' => $state.'/storage',
    'APP_PACKAGES_CACHE' => $state.'/packages.php',
    'APP_SERVICES_CACHE' => $state.'/services.php',
    'APP_CONFIG_CACHE' => $state.'/config.php',
    'APP_EVENTS_CACHE' => $state.'/events.php',
    'APP_ROUTES_CACHE' => $state.'/routes.php',
    'VIEW_COMPILED_PATH' => $views,
    'SESSION_DRIVER' => 'array',
    'CACHE_STORE' => 'array',
    'QUEUE_CONNECTION' => 'sync',
] as $name => $value) {
    $_SERVER[$name] = $_ENV[$name] = $value;
}

$app = require __DIR__.'/skeleton.php';
if (__DIR__ === '/__phpc__/bootstrap') {
    require __DIR__.'/compiled-views.php';
}
return $app;

<?php
declare(strict_types=1);

// Only run on a trusted installation. Boot the same HTTP providers and
// directives that would compile the views during a request.
require $root.'/vendor/autoload.php';
$app = require $root.'/bootstrap/app.php';
$app->make(Illuminate\Contracts\Http\Kernel::class)->bootstrap();
// The debug renderer's namespace is normally registered only in debug
// mode. Its packaged views still need component resolution at build time.
$app['view']->addNamespace('laravel-exceptions-renderer',
    $root.'/vendor/laravel/framework/src/Illuminate/Foundation/resources/exceptions/renderer');
$compiler = $app->make('blade.compiler');

return static function (string $path, string $source) use ($compiler): string {
    if (!str_ends_with($path, '.blade.php')) {
        throw new RuntimeException("No Blade compiler for $path");
    }
    $compiler->setPath('/__phpc__/'.$path);
    $php = $compiler->compileString($source);
    // Even an entirely static view must have an explicit PHP module.
    foreach (PhpToken::tokenize($php) as $token) {
        if ($token->is([T_OPEN_TAG, T_OPEN_TAG_WITH_ECHO])) {
            return $php;
        }
    }
    return $php.'<?php /* static view */';
};

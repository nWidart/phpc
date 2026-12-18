<?php
declare(strict_types=1);

use Illuminate\View\Compilers\CompilerInterface;
use Illuminate\View\Engines\CompilerEngine;
use Illuminate\View\Engines\EngineResolver;

// In the strict executable every packaged Blade view is already a module.
// Keep the original engine for external and dynamically generated views.
$app->afterResolving('view.engine.resolver', static function (EngineResolver $resolver, $app): void {
    $resolver->register('blade', static function () use ($app) {
        $compiler = new class($app['blade.compiler']) implements CompilerInterface {
            public function __construct(private CompilerInterface $original) {}

            private function packaged(string $path): bool
            {
                return str_starts_with($path, '/__phpc__/') && str_ends_with($path, '.blade.php')
                    && is_file($path);
            }

            public function getCompiledPath($path)
            {
                return $this->packaged($path) ? $path : $this->original->getCompiledPath($path);
            }

            public function isExpired($path)
            {
                return !$this->packaged($path) && $this->original->isExpired($path);
            }

            public function compile($path)
            {
                if (!$this->packaged($path)) {
                    $this->original->compile($path);
                }
            }
        };
        $engine = new CompilerEngine($compiler, $app['files']);
        $app->terminating(static fn () => $engine->forgetCompiledOrNotExpired());
        return $engine;
    });
});

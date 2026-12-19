<?php

namespace App;

use App\Controller\HallController;
use Symfony\Bundle\FrameworkBundle\FrameworkBundle;
use Symfony\Bundle\FrameworkBundle\Kernel\MicroKernelTrait;
use Symfony\Component\DependencyInjection\Loader\Configurator\ContainerConfigurator;
use Symfony\Component\HttpKernel\Kernel as BaseKernel;
use Symfony\Component\HttpKernel\KernelEvents;
use Symfony\Component\Routing\Loader\Configurator\RoutingConfigurator;

// Everything is declared in code. A web executable packages compiled PHP,
// so attribute and directory discovery cannot read the sources at runtime.
class Kernel extends BaseKernel
{
    use MicroKernelTrait;

    // The harness counts boots: one per request in a fresh lifecycle, one
    // per lifecycle in a persistent worker.
    public function __construct(string $environment, bool $debug)
    {
        parent::__construct($environment, $debug);
        error_log('phpc fixture kernel created');
    }

    public function registerBundles(): iterable
    {
        yield new FrameworkBundle();
    }

    // Keep writable state outside the packaged project.
    public function getCacheDir(): string
    {
        return getenv('APP_CACHE_DIR').'/'.$this->environment;
    }

    public function getLogDir(): string
    {
        return getenv('APP_LOG_DIR');
    }

    private function configureContainer(ContainerConfigurator $container): void
    {
        $container->extension('framework', [
            'secret' => '%env(APP_SECRET)%',
            'http_method_override' => false,
            'handle_all_throwables' => true,
            'php_errors' => ['log' => true],
            'router' => ['utf8' => true],
            'session' => [
                'handler_id' => null,
                'save_path' => getenv('APP_SESSION_DIR'),
                'cookie_secure' => 'auto',
            ],
        ]);
        $services = $container->services()->defaults()->autowire()->autoconfigure();
        $services->set(Visits::class);
        $services->set(HallController::class)->public()->tag('controller.service_arguments');
        $services->set(JsonErrors::class)->tag('kernel.event_listener', ['event' => KernelEvents::EXCEPTION]);
    }

    private function configureRoutes(RoutingConfigurator $routes): void
    {
        $routes->add('hall', '/halls/{id}')->controller([HallController::class, 'show'])
            ->requirements(['id' => '\d+'])->methods(['GET', 'HEAD']);
        $routes->add('echo', '/echo')->controller([HallController::class, 'echo'])->methods(['POST', 'PUT']);
        $routes->add('fail', '/fail')->controller([HallController::class, 'fail']);
        $routes->add('session', '/session')->controller([HallController::class, 'session']);
        $routes->add('away', '/away')->controller([HallController::class, 'away']);
    }
}

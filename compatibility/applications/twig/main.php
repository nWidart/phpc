<?php

declare(strict_types=1);

use App\SeatPlan;
use Twig\Cache\FilesystemCache;
use Twig\Environment;
use Twig\Error\LoaderError;
use Twig\Loader\FilesystemLoader;

require __DIR__.'/vendor/autoload.php';

$hall = require __DIR__.'/config/hall.php';
$capacity = (new SeatPlan)->capacity($hall['rows'], $hall['width']);
$cache = new FilesystemCache(getenv('PHPC_STATE_DIR'));
$twig = new Environment(new FilesystemLoader('templates', __DIR__), [
    'cache' => $cache,
    'autoescape' => 'html',
    'strict_variables' => true,
]);

try {
    $name = $argv[1].'.html.twig';
    $key = $cache->generateKey($name, $twig->getTemplateClass($name));
    $template = $twig->load($name);
    if ((new ReflectionClass($template->unwrap()))->getFileName() !== $key) {
        throw new LogicException('template did not load from the disk cache');
    }
    echo $template->render(['label' => $hall['label'], 'free' => $capacity - (int) $argv[2]]);
} catch (LoaderError $error) {
    fwrite(STDERR, get_class($error)."\n");
    exit(3);
}

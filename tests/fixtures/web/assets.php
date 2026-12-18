<?php
require dirname(__DIR__).'/vendor/autoload.php';

// Discover a second module without executing it.
if (false) require __DIR__.'/other.php';

file_put_contents('dispatch', 'x', FILE_APPEND);
header('X-Worker: '.getmypid());
switch ($_SERVER['REQUEST_URI']) {
    case '/hold':
        echo 'busy';
        flush();
        while (!file_exists('release')) usleep(10000);
        echo 'done';
        break;
    case '/report.v2':
        $manifest = json_decode(file_get_contents(__DIR__.'/build/manifest.json'), true);
        $vite = json_decode(file_get_contents(__DIR__.'/build/.vite/manifest.json'), true);
        echo $manifest['main']['file'], ' ', $vite['icon']['file'];
        break;
    case '/app.css':
        echo 'dynamic ', $_SERVER['REQUEST_METHOD'];
        break;
    default:
        http_response_code(404);
        echo 'missing from front controller';
}

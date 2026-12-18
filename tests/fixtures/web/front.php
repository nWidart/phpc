<?php
declare(strict_types=1);

function add(int $x, int $y): int { return $x + $y; }

require dirname(__DIR__).'/vendor/autoload.php';
header('X-Worker: '.getmypid());
header('X-App: '.Example\Greeting::text());
if (getenv('PHPC_WORKER_FD') !== false || $_SERVER['SCRIPT_FILENAME'] !== __FILE__
    || $_SERVER['DOCUMENT_ROOT'] !== __DIR__) {
    throw new Exception('invalid worker environment');
}
switch ($_SERVER['REQUEST_URI']) {
    case '/native':
        echo add(40, 2);
        break;
    case '/overflow':
        try { add(PHP_INT_MAX, 1); }
        catch (TypeError $e) { echo $e->getMessage(); }
        break;
    case '/exit':
        register_shutdown_function(function () { echo 'done'; });
        exit(23);
    case '/error':
        throw new RuntimeException('worker exception');
    case '/crash':
        file_put_contents('effects', 'once', FILE_APPEND);
        posix_kill(getmypid(), 9);
        break;
    case '/redirect':
        header('Location: /native');
        break;
    case '/cookies':
        header('X-List: first');
        header('X-List: second', false);
        setcookie('one', 'a');
        setcookie('two', 'b');
        echo json_encode($_COOKIE);
        break;
    case '/missing':
        http_response_code(404);
        echo 'missing';
        break;
    case '/method':
        http_response_code(405);
        header('Allow: POST');
        break;
    case '/binary':
        header('Content-Type: application/octet-stream');
        echo file_get_contents('php://input');
        break;
    default:
        header('Content-Type: application/json');
        echo json_encode([
            $_SERVER['REQUEST_METHOD'], $_SERVER['REQUEST_URI'], $_SERVER['QUERY_STRING'] ?? null,
            $_SERVER['SCRIPT_NAME'], $_SERVER['PHP_SELF'], $_SERVER['PATH_INFO'] ?? null,
            $_GET, $_POST, $_COOKIE, $_SERVER['CONTENT_TYPE'] ?? null, file_get_contents('php://input'),
        ], JSON_THROW_ON_ERROR);
}

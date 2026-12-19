<?php
declare(strict_types=1);

// One request of the isolation fixture. index.php runs it in a fresh
// lifecycle per request, worker.php once per phpc_handle_request() call.
// Every response must be byte-for-byte equal in both modes, except /static.

final class Counter
{
    public static int $hits = 0;
}

function report(): void
{
    $server = [];
    foreach (['REQUEST_METHOD', 'REQUEST_URI', 'QUERY_STRING', 'CONTENT_TYPE', 'HTTP_COOKIE',
        'HTTP_X_TEST', 'PHP_AUTH_USER', 'REMOTE_ADDR', 'HTTPS'] as $name) {
        if (isset($_SERVER[$name])) {
            $server[$name] = $_SERVER[$name];
        }
    }
    echo json_encode([
        'get' => $_GET, 'post' => $_POST, 'cookie' => $_COOKIE, 'files' => $_FILES,
        'request' => $_REQUEST, 'server' => $server, 'input' => file_get_contents('php://input'),
        'status' => http_response_code(), 'headers' => headers_list(), 'sent' => headers_sent(),
        'level' => ob_get_level(), 'precision' => ini_get('precision'),
        'session' => [session_status(), session_id(), isset($_SESSION)],
        'error' => error_get_last(), 'globals' => isset($GLOBALS['leak']),
        'cwd' => getcwd() === WORKER_CWD,
    ]);
}

function respond(): void
{
    switch (strtok($_SERVER['REQUEST_URI'], '?')) {
        case '/state':
            report();
            break;
        case '/headers':
            http_response_code(201);
            header('X-List: first');
            header('X-List: second', false);
            setcookie('one', 'a');
            header_remove('X-Powered-By');
            echo 'headers';
            break;
        case '/buffers':
            ob_start();
            echo 'outer ';
            ob_start(static fn (string $text): string => strtoupper($text));
            echo 'inner';
            // Leave both buffers open. Request shutdown flushes them.
            break;
        case '/upload':
            $file = $_FILES['file'];
            if (!is_uploaded_file($file['tmp_name']) || file_get_contents($file['tmp_name']) !== "a\0b") {
                throw new Exception('wrong upload');
            }
            echo $file['tmp_name'];
            break;
        case '/session':
            session_id('workertest');
            session_start();
            $_SESSION['n'] = ($_SESSION['n'] ?? 0) + 1;
            echo 'session '.$_SESSION['n'];
            break;
        case '/ini':
            ini_set('precision', '3');
            set_time_limit(100);
            chdir('/');
            echo 1 / 3;
            break;
        case '/warning':
            echo @$undefined ?? 'warning';
            trigger_error('noticed', E_USER_NOTICE);
            break;
        case '/shutdown':
            register_shutdown_function(static function (): void { echo ' late'; });
            echo 'early';
            break;
        case '/global':
            $GLOBALS['leak'] = 1;
            echo 'global';
            break;
        case '/exit':
            echo 'bye';
            exit(7);
        case '/exception':
            throw new RuntimeException('worker fixture exception');
        case '/fatal':
            echo 'before';
            ini_set('memory_limit', '4M');
            str_repeat('x', 8 << 20);
            break;
        case '/save-path':
            // worker.php lists session.save_path: the worker keeps the first
            // value a request sets and retires after a different one.
            ini_set('session.save_path', $_SERVER['QUERY_STRING']);
            echo ini_get('session.save_path');
            break;
        case '/static':
            echo 'static '.++Counter::$hits;
            break;
        default:
            http_response_code(404);
            echo 'missing';
    }
}

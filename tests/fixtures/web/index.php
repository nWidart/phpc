<?php
declare(strict_types=1);

function add(int $x, int $y): int { return $x + $y; }
require_once __DIR__.'/helper.php';
require_once __DIR__.'/helper.php';

if (PHP_SAPI !== 'cgi-fcgi' || function_exists('cli_set_process_title') || isset($argv)
    || isset($_SERVER['argv']) || $_SERVER['SCRIPT_FILENAME'] !== __FILE__
    || $_SERVER['SCRIPT_NAME'] !== '/index.php' || $_SERVER['PHP_SELF'] !== '/index.php'.$_SERVER['PATH_INFO']
    || $_SERVER['PATH_INFO'] !== explode('?', $_SERVER['REQUEST_URI'], 2)[0]
    || $_SERVER['DOCUMENT_ROOT'] !== __DIR__ || realpath(__FILE__) !== __FILE__
    || get_included_files() !== [__FILE__, __DIR__.'/helper.php']) {
    throw new Exception('wrong web profile or virtual paths');
}

register_shutdown_function(function () {
    echo 'shutdown';
    chdir('/');
});

switch ($_SERVER['REQUEST_URI']) {
    case '/form?a=x%2By&b=2':
        $expected = [
            'REQUEST_METHOD' => 'POST', 'QUERY_STRING' => 'a=x%2By&b=2',
            'SERVER_PROTOCOL' => 'HTTP/1.1', 'REQUEST_SCHEME' => 'https', 'HTTPS' => 'on',
            'SERVER_NAME' => 'site.test', 'SERVER_ADDR' => '127.0.0.1', 'SERVER_PORT' => '8443',
            'REMOTE_ADDR' => '192.0.2.1', 'REMOTE_PORT' => '2001', 'HTTP_HOST' => 'site.test:8443',
            'CONTENT_TYPE' => 'application/x-www-form-urlencoded', 'CONTENT_LENGTH' => '39',
            'HTTP_COOKIE' => 'first=a%20b; second=c', 'HTTP_X_LIST' => 'one, two',
            'PHP_AUTH_USER' => 'u', 'PHP_AUTH_PW' => 'p',
        ];
        foreach ($expected as $name => $value) {
            if ($_SERVER[$name] !== $value) throw new Exception("wrong $name");
        }
        if ($_GET !== ['a' => 'x+y', 'b' => '2'] || $_POST !== ['fields' => ['one', 'two words']]
            || $_COOKIE !== ['first' => 'a b', 'second' => 'c'] || isset($_SERVER['HTTP_PROXY'])
            || filter_input(INPUT_GET, 'a') !== 'x+y'
            || file_get_contents('php://input') !== 'fields%5B%5D=one&fields%5B%5D=two+words') {
            throw new Exception('wrong PHP inputs');
        }
        http_response_code(201);
        header('X-List: first');
        header('X-List: second', false);
        setcookie('one', 'a');
        setcookie('two', 'b');
        $GLOBALS['changed'] = 1;
        ini_set('precision', '3');
        ob_start();
        echo add(40, 2), ' ', implode(',', get_loaded_extensions());
        ob_end_flush();
        break;
    case '/overflow':
    case '/success':
        if ($_GET || $_POST || $_COOKIE || $_FILES || file_get_contents('php://input') !== ''
            || isset($GLOBALS['changed']) || ini_get('precision') !== '5'
            || $_SERVER['REMOTE_ADDR'] !== '192.0.2.2' || $_SERVER['REMOTE_PORT'] !== '2002'
            || isset($_SERVER['HTTPS']) || isset($_SERVER['HTTP_X_LIST'])
            || isset($_SERVER['PHP_AUTH_USER']) || isset($_SERVER['CONTENT_TYPE'])) {
            throw new Exception('request state leaked');
        }
        if ($_SERVER['REQUEST_URI'] === '/success') {
            echo add(1, 2);
            break;
        }
        try { add(PHP_INT_MAX, 1); }
        catch (TypeError $e) { echo $e->getMessage(); }
        break;
    case '/exception':
        throw new RuntimeException('worker test exception');
    case '/exit':
        exit(23);
    case '/upload':
        $f = $_FILES['file'];
        if ($f['name'] !== 'data.bin' || $f['error'] !== UPLOAD_ERR_OK
            || !is_uploaded_file($f['tmp_name']) || file_get_contents($f['tmp_name']) !== "a\0b") {
            throw new Exception('wrong upload');
        }
        echo $f['tmp_name'];
        break;
    case '/binary':
        echo file_get_contents('php://input');
        break;
    case '/head':
        echo 'ignored';
}

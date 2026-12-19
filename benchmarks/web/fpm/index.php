<?php
// Disposable loopback fixture. The client IDs are test data, not credentials.
declare(strict_types=1);

function add(int $a, int $b): int { return $a + $b; }

$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
if ($path === '/profile') {
    $extensions = get_loaded_extensions();
    sort($extensions);
    echo json_encode([
        'version' => PHP_VERSION,
        'zts' => PHP_ZTS,
        'extensions' => $extensions,
        'memory_limit' => ini_get('memory_limit'),
        'sessions' => ini_get('session.save_handler'),
        'opcache' => ini_get('opcache.enable'),
        'jit_buffer' => ini_get('opcache.jit_buffer_size'),
        'sqlite' => SQLite3::version()['versionString'],
        'sapi' => PHP_SAPI,
        'file_only' => ini_get('opcache.file_cache_only'),
        'cached' => opcache_is_script_cached(__FILE__),
    ]);
    return;
}

session_save_path('/tmp');
session_start(['gc_probability' => 0, 'cookie_httponly' => 1]);
$db = new PDO('sqlite:/tmp/cart.sqlite');
if ($path === '/login') {
    $db->exec('CREATE TABLE IF NOT EXISTS cart (user INTEGER PRIMARY KEY, items INTEGER)');
    $user = (int) $_POST['user'];
    $db->prepare('INSERT INTO cart VALUES (?, 0)')->execute([$user]);
    $_SESSION['user'] = $user;
    echo "welcome $user";
    return;
}
if (!isset($_SESSION['user'])) {
    http_response_code(401);
    echo 'login required';
    return;
}
$user = $_SESSION['user'];
switch ($path) {
    case '/cart':
        $query = $db->prepare('SELECT items FROM cart WHERE user = ?');
        $query->execute([$user]);
        echo "$user:", $query->fetchColumn();
        return;
    case '/add':
        if (($_POST['user'] ?? '') !== (string) $user) {
            http_response_code(403);
            echo 'wrong cart';
            return;
        }
        $db->prepare('UPDATE cart SET items = items + 1 WHERE user = ?')->execute([$user]);
        echo "added $user";
        return;
    case '/quote':
        require __DIR__.'/quote.php';
        return;
    case '/guard':
        echo add(40, 2);
        return;
    case '/overflow':
        try {
            add(PHP_INT_MAX, 1);
        } catch (TypeError $error) {
            http_response_code(422);
            echo $error->getMessage();
        }
        return;
    default:
        http_response_code(404);
        echo 'missing';
}

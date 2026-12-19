<?php
// Disposable test routes only. Never include these in a deployed application.
require __DIR__.'/../vendor/autoload.php';

$state = getenv('PHPC_STATE_DIR');
$path = $_SERVER['REQUEST_URI'];
$pid = getmypid();
header("X-Worker: $pid");
if (isset($_SERVER['HTTP_X_MARK'])) {
    header('X-Mark: '.$_SERVER['HTTP_X_MARK']);
}

switch ($path) {
    case '/identity':
        echo json_encode([
            $_SERVER['HTTP_HOST'], $_SERVER['SERVER_NAME'], $_SERVER['SERVER_PORT'],
            $_SERVER['REQUEST_SCHEME'], $_SERVER['HTTPS'] ?? null, $_SERVER['REMOTE_ADDR'],
            array_values(preg_grep('/^HTTP_(FORWARDED|X_FORWARDED_|X_REAL_IP)/', array_keys($_SERVER))),
        ]);
        return;
    case '/clean':
        echo json_encode([$_SERVER['PHP_AUTH_USER'] ?? null, $_SERVER['PHP_AUTH_PW'] ?? null,
                          $_SERVER['HTTP_AUTHORIZATION'] ?? null, $_SERVER['HTTP_X_MARK'] ?? null,
                          $_COOKIE, $_POST, $_FILES, $GLOBALS['previous'] ?? null]);
        return;
    case '/stream':
    case '/blocked':
        $chunk = str_repeat('abcdefgh', 8192);
        for ($i = 0; $i < ($path === '/stream' ? 64 : 1024); ++$i) {
            echo $chunk;
            flush();
        }
        if ($path === '/blocked') touch("$state/finished");
        return;
    case '/hold':
    case '/drain':
    case '/cancel':
    case '/write':
    case '/partial':
        if ($path === '/write' || $path === '/partial') {
            file_put_contents($state.$path.'s', "$pid\n", FILE_APPEND | LOCK_EX);
        }
        if ($path === '/partial') {
            echo 'started';
            flush();
        }
        if ($path === '/cancel' && !is_uploaded_file($_FILES['file']['tmp_name'])) {
            throw new RuntimeException('missing temporary upload');
        }
        file_put_contents($state.$path.'-'.$pid, $_FILES['file']['tmp_name'] ?? 'active');
        while (!is_file("$state/release")) usleep(10000);
        echo 'finished';
        return;
    case '/queued':
        touch("$state/dispatched");
        return;
    case '/memory':
        ini_set('memory_limit', '16M');
        echo strlen(str_repeat('x', 24 * 1024 * 1024));
        return;
    case '/work':
        $GLOBALS['previous'] = true;
        echo strlen(file_get_contents('php://input'));
        return;
}

$db = new PDO("sqlite:$state/sessions.sqlite");
$db->exec('CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, data BLOB)');
session_set_save_handler(new class($db) implements SessionHandlerInterface {
    public function __construct(private PDO $db) {}
    public function open(string $path, string $name): bool { return true; }
    public function close(): bool { return true; }
    public function gc(int $max_lifetime): int { return 0; }

    public function read(string $id): string {
        $query = $this->db->prepare('SELECT data FROM sessions WHERE id = ?');
        $query->execute([$id]);
        return $query->fetchColumn() ?: '';
    }

    public function write(string $id, string $data): bool {
        return $this->db->prepare('REPLACE INTO sessions VALUES (?, ?)')->execute([$id, $data]);
    }

    public function destroy(string $id): bool {
        return $this->db->prepare('DELETE FROM sessions WHERE id = ?')->execute([$id]);
    }
});
session_start();
if ($path === '/login') {
    $user = $_SERVER['PHP_AUTH_USER'] ?? '';
    if (!in_array($user, ['Alice', 'Bob'], true) || $_SERVER['PHP_AUTH_PW'] !== "test-$user") {
        http_response_code(401);
        return;
    }
    // Require both authenticated requests to be in PHP simultaneously.
    touch("$state/login-$user");
    $other = $user === 'Alice' ? 'Bob' : 'Alice';
    while (!is_file("$state/login-$other")) usleep(10000);
    session_regenerate_id(true);
    $_SESSION = ['user' => $user, 'token' => bin2hex(random_bytes(16))];
    echo $_SESSION['token'];
    return;
}
if (!isset($_SESSION['user'])) {
    http_response_code(401);
    return;
}
$user = $_SESSION['user'];
$file = "$state/note-$user";
if ($path === '/result') {
    header('Content-Type: application/json');
    echo json_encode(['name' => $user, 'file' => is_file($file) ? file_get_contents($file) : null]);
    return;
}
if ($_SERVER['REQUEST_METHOD'] !== 'POST' || !hash_equals($_SESSION['token'], $_POST['_token'] ?? '')) {
    http_response_code(419);
    return;
}
if ($path === '/logout') {
    session_destroy();
} elseif ($path === '/save' && $_POST['name'] === $user && move_uploaded_file($_FILES['file']['tmp_name'], $file)) {
    header('Location: /result', true, 302);
} else {
    http_response_code(400);
}

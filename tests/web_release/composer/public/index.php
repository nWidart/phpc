<?php
require __DIR__.'/../vendor/autoload.php';

if (!interface_exists(\Psr\Container\ContainerInterface::class)) {
    throw new RuntimeException('missing dependency');
}
$state = getenv('PHPC_STATE_DIR');
session_save_path($state);
session_start();
$_SESSION['token'] ??= bin2hex(random_bytes(16));
$file = $state.'/upload-'.hash('sha256', session_id());

switch ($_SERVER['REQUEST_URI']) {
    case '/':
        echo '<link rel="stylesheet" href="/app.css"><script src="/app.js"></script>',
             '<h1>Inbox A</h1><form action="/save" method="post" enctype="multipart/form-data">',
             '<input type="hidden" name="_token" value="', $_SESSION['token'], '">',
             '<input name="name"><input type="file" name="file"><button>Save</button></form>';
        break;
    case '/save':
        if ($_SERVER['REQUEST_METHOD'] !== 'POST' ||
            !hash_equals($_SESSION['token'], $_POST['_token'] ?? '')) {
            http_response_code(419);
            break;
        }
        if (!move_uploaded_file($_FILES['file']['tmp_name'], $file)) {
            throw new RuntimeException('upload failed');
        }
        $_SESSION['name'] = $_POST['name'];
        header('Location: /result', true, 302);
        break;
    case '/result':
        header('Content-Type: application/json');
        echo json_encode(['name' => $_SESSION['name'] ?? null,
                          'file' => is_file($file) ? file_get_contents($file) : null]);
        break;
    default:
        http_response_code(404);
}

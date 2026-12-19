<?php
if (!extension_loaded('pdo') || !extension_loaded('pdo_sqlite')
    || !in_array('sqlite', PDO::getAvailableDrivers(), true)) {
    fwrite(STDERR, "Missing PDO SQLite\n");
    exit(2);
}

if (($argv[1] ?? '') === 'extensions') {
    exit(0);
}
if (!getenv('SITE_SECRET') || !in_array($argv[1] ?? '', ['install', 'activate', 'render'], true)) {
    exit(2);
}

$_SERVER['HTTP_HOST'] = $_SERVER['SERVER_NAME'] = 'site.invalid';
$_SERVER['SERVER_PORT'] = '80';
$_SERVER['SERVER_PROTOCOL'] = 'HTTP/1.1';
$_SERVER['REQUEST_METHOD'] = 'GET';
$_SERVER['REQUEST_URI'] = '/';
$_SERVER['SCRIPT_NAME'] = $_SERVER['PHP_SELF'] = '/index.php';
define('ABSPATH', __DIR__ . '/vendor/compat/wordpress/');

if ($argv[1] === 'render') {
    require ABSPATH . 'index.php';
    return;
}

define('WP_INSTALLING', $argv[1] === 'install');
require ABSPATH . 'wp-load.php';
if (!$wpdb instanceof WP_SQLite_DB) {
    exit(3);
}

if (WP_INSTALLING) {
    require_once ABSPATH . 'wp-admin/includes/upgrade.php';
    $owner = wp_install('Fixture', 'editor', 'editor@site.invalid', false, '', bin2hex(random_bytes(24)));
    $page = wp_insert_post([
        'post_author' => $owner['user_id'],
        'post_status' => 'publish',
        'post_type' => 'page',
        'post_title' => 'WordPress',
        'post_content' => 'Hello from SQLite',
    ]);
    if (!$page || !update_option('page_on_front', $page) || !update_option('show_on_front', 'page')) {
        exit(4);
    }
    echo "installed\n";
    return;
}

require_once ABSPATH . 'wp-admin/includes/plugin.php';
$plugin = 'fixture/fixture.php';
if ((get_plugins('/fixture')['fixture.php']['Name'] ?? '') !== 'Fixture greeting') {
    fwrite(STDERR, "Plugin header missing\n");
    exit(5);
}
if (activate_plugin($plugin) !== null || !is_plugin_active($plugin)) {
    exit(6);
}
echo "activated\n";

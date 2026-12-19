<?php
// The runner supplies a private working directory and a fresh secret per site.
define('DB_PATH', getcwd() . '/db/site.sqlite');
// Even a failed drop-in must never fall back to a real MySQL socket.
define('DB_HOST', 'localhost:' . getcwd() . '/db/absent.sock');
define('DB_NAME', 'wordpress');
define('DB_CHARSET', 'utf8mb4');
define('DB_COLLATE', '');
$table_prefix = 'wp_';

define('WP_DEFAULT_THEME', 'fixture');
define('WP_HOME', 'http://site.invalid');
define('WP_SITEURL', WP_HOME);
define('DISALLOW_FILE_MODS', true);
define('DISABLE_WP_CRON', true);
define('WP_HTTP_BLOCK_EXTERNAL', true);
define('WP_TEMP_DIR', getcwd());
define('WP_DEBUG_DISPLAY', true);
define('WP_DISABLE_FATAL_ERROR_HANDLER', true);

foreach (['AUTH', 'SECURE_AUTH', 'LOGGED_IN', 'NONCE'] as $scheme) {
    foreach (['_KEY', '_SALT'] as $suffix) {
        define($scheme . $suffix, hash_hmac('sha256', $scheme . $suffix, getenv('SITE_SECRET')));
    }
}

// Install hooks before WordPress loads, including for same-site HTTP requests.
$GLOBALS['wp_filter']['pre_http_request'][10][] = [
    'function' => static fn() => new WP_Error('offline'), 'accepted_args' => 0,
];
$GLOBALS['wp_filter']['pre_wp_mail'][10][] = [
    'function' => static fn() => true, 'accepted_args' => 0,
];
require ABSPATH . 'wp-settings.php';

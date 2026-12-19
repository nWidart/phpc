<?php

// Usage: main.php GET URI
// Renders one front-end request through WordPress's index.php and prints the
// normalized response. WordPress defines constants and globals while loading,
// so one process handles exactly one request.
//
// The CLI SAPI discards header(), so this entry records the headers that
// WP::send_headers() passes through the wp_headers filter, plus the status.

if ($argc !== 3 || $argv[1] !== 'GET' || !getenv('SITE_SECRET')) {
    fwrite(STDERR, "Usage: main.php GET URI\n");
    exit(64);
}

$_SERVER['HTTP_HOST'] = $_SERVER['SERVER_NAME'] = 'site.invalid';
$_SERVER['SERVER_PORT'] = '80';
$_SERVER['SERVER_PROTOCOL'] = 'HTTP/1.1';
$_SERVER['REQUEST_METHOD'] = 'GET';
$_SERVER['REQUEST_URI'] = $argv[2];
$_SERVER['SCRIPT_NAME'] = $_SERVER['PHP_SELF'] = '/index.php';
$query = parse_url($argv[2], PHP_URL_QUERY);
$_SERVER['QUERY_STRING'] = $query ?? '';
parse_str($_SERVER['QUERY_STRING'], $_GET);
define('ABSPATH', __DIR__ . '/vendor/compat/wordpress/');

$GLOBALS['baseline_headers'] = [];
$GLOBALS['wp_filter']['wp_headers'][PHP_INT_MAX][] = [
    'function' => static function (array $headers): array {
        $GLOBALS['baseline_headers'] = $headers;
        return $headers;
    },
    'accepted_args' => 1,
];

ob_start();
register_shutdown_function(static function (): void {
    $body = ob_get_clean();
    $headers = array_change_key_case($GLOBALS['baseline_headers']);
    ksort($headers);
    $text = http_response_code() . "\n";
    foreach ($headers as $name => $value) {
        $text .= $name . ': ' . $value . "\n";
    }
    echo $text, "\n", rtrim((string) $body), "\n";
});

require ABSPATH . 'index.php';

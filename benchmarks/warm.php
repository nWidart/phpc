<?php
declare(strict_types=1);

// With no fixture, probe this PHP configuration before admitting it to the run.
$script = $argv[1] ?? __FILE__;
$checksums = $elapsed = [];
if ($argc > 1) {
    require $script;
    $iterations = (int) $argv[2];
    $warmups = (int) $argv[3];
    $samples = (int) $argv[4];
    for ($i = -$warmups; $i < $samples; ++$i) {
        $start = hrtime(true);
        $result = batch($iterations);
        $end = hrtime(true);
        $checksums[] = $result;
        if ($i >= 0) {
            $elapsed[] = $end - $start;
        }
    }
}

$status = function_exists('opcache_get_status') ? opcache_get_status(false) : false;
echo json_encode([
    'opcache' => $status['opcache_enabled'] ?? false,
    'cached' => $status && opcache_is_script_cached($script),
    'jit' => $status['jit']['on'] ?? false,
    'checksums' => $checksums,
    'elapsed_ns' => $elapsed,
], JSON_THROW_ON_ERROR);

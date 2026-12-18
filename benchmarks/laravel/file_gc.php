<?php
// Cost of synchronous file session collection, isolated from the load test.
declare(strict_types=1);

use Illuminate\Filesystem\Filesystem;
use Illuminate\Session\FileSessionHandler;

if ($argc !== 2) {
    fwrite(STDERR, "Usage: php -n file_gc.php LARAVEL_ROOT\n");
    exit(2);
}
require $argv[1].'/vendor/autoload.php';

$directory = sys_get_temp_dir().'/phpc-gc-'.bin2hex(random_bytes(16));
if (!mkdir($directory, 0700)) {
    throw new RuntimeException('Cannot create private session directory');
}
$files = new Filesystem();
$handler = new FileSessionHandler($files, $directory, 120);
try {
    $previous = 0;
    foreach ([0, 250, 1000, 2000] as $count) {
        for ($i = $previous; $i < $count; $i++) {
            $handler->write(sprintf('%040d', $i), 'live');
        }
        $previous = $count;
        // Outside timing verify that the expired file alone is swept.
        $handler->write('expired', 'old');
        touch($directory.'/expired', time() - 8000);
        if ($handler->gc(7200) !== 1 || is_file($directory.'/expired')) {
            throw new RuntimeException('Expected one expired session');
        }
        $samples = [];
        for ($i = 0; $i < 30; $i++) {
            $start = hrtime(true);
            $removed = $handler->gc(7200);
            $samples[] = hrtime(true) - $start;
            if ($removed !== 0) {
                throw new RuntimeException('Unexpected collection of live sessions');
            }
        }
        if (count($files->files($directory)) !== $count) {
            throw new RuntimeException('Unexpected session count');
        }
        sort($samples);
        echo json_encode(['live' => $count, 'p50_ns' => $samples[14],
            'p95_ns' => $samples[28], 'max_ns' => $samples[29]], JSON_THROW_ON_ERROR)."\n";
    }
} finally {
    $files->deleteDirectory($directory);
}

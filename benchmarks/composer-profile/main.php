<?php
declare(strict_types=1);

require __DIR__."/workload.php";

$input = $argv[1];
if (!isset($argv[2])) {
    try {
        echo workload($input);
    } catch (TypeError $error) {
        echo get_class($error), ': ', $error->getMessage();
    }
    exit;
}

$count = (int) $argv[2];
$warmup = [];
for ($i = 0; $i < 10; ++$i) {
    $warmup[] = workload($input);
}
$results = [];
$start = hrtime(true);
for ($i = 0; $i < $count; ++$i) {
    $results[] = workload($input);
}
$elapsed = hrtime(true) - $start;
echo json_encode([$elapsed, $warmup, $results], JSON_THROW_ON_ERROR);

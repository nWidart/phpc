<?php
declare(strict_types=1);

// Usage: driver.php [fixture case warmups samples calls]
// With no arguments, report this PHP configuration only.
// Each call site is a literal call, so no variable function lookup enters the loop.
$script = $argv[1] ?? __FILE__;
$case = $argv[2] ?? 'none';
$warmups = (int) ($argv[3] ?? 0);
$samples = (int) ($argv[4] ?? 0);
$calls = (int) ($argv[5] ?? 0);
$a = 2;
$b = 3;
$max = PHP_INT_MAX;
$one = 1;

// Warm hrtime itself, then record back-to-back timer reads.
$timer = [];
for ($i = 0; $i < 72; ++$i) {
    $start = hrtime(true);
    $end = hrtime(true);
    if ($i >= 8) {
        $timer[] = $end - $start;
    }
}

$first = $firstResult = null;
$control = $checksums = $controlNs = $caseNs = [];
if ($argc > 1) {
    require $script;
    // The first call in this process: includes any lazy binding, allocation and cache miss.
    $start = hrtime(true);
    if ($case === 'native') {
        $firstResult = clamp($a, $b);
    } elseif ($case === 'fallback') {
        $firstResult = clamp($max, $one);
    } elseif ($case === 'ordinary') {
        $firstResult = sign($a, $b);
    } elseif ($case !== 'none') {
        fwrite(STDERR, "unknown case $case\n");
        exit(2);
    }
    $end = hrtime(true);
    if ($case !== 'none') {
        $first = $end - $start;
    }

    for ($n = $case === 'none' ? 0 : -$warmups; $case !== 'none' && $n < $samples; ++$n) {
        // Control: the same loop and accumulation without a call.
        $sum = 0;
        $start = hrtime(true);
        for ($i = 0; $i < $calls; ++$i) { $sum += $a; }
        $end = hrtime(true);
        $control[] = $sum;
        $controlElapsed = $end - $start;

        $sum = 0;
        if ($case === 'native') {
            $start = hrtime(true);
            for ($i = 0; $i < $calls; ++$i) { $sum += clamp($a, $b); }
            $end = hrtime(true);
        } elseif ($case === 'fallback') {
            $start = hrtime(true);
            for ($i = 0; $i < $calls; ++$i) { $sum += clamp($max, $one); }
            $end = hrtime(true);
        } else {
            $start = hrtime(true);
            for ($i = 0; $i < $calls; ++$i) { $sum += sign($a, $b); }
            $end = hrtime(true);
        }
        $checksums[] = $sum;
        if ($n >= 0) {
            $controlNs[] = $controlElapsed;
            $caseNs[] = $end - $start;
        }
    }
}

$status = function_exists('opcache_get_status') ? opcache_get_status(false) : false;
echo json_encode([
    'opcache' => $status['opcache_enabled'] ?? false,
    'cached' => $status && opcache_is_script_cached($script),
    'jit' => $status['jit']['on'] ?? false,
    'php' => PHP_VERSION,
    'timer_ns' => $timer,
    'first_ns' => $first,
    'first_result' => $firstResult,
    'control_checksums' => $control,
    'checksums' => $checksums,
    'control_ns' => $controlNs,
    'case_ns' => $caseNs,
], JSON_THROW_ON_ERROR), "\n";

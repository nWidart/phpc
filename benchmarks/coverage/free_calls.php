<?php
declare(strict_types=1);

function rate(int $n): int { return $n * 7; }
function direct(int $n): int { return $n * 7 + 3; }
function line(int $n): int { return rate($n) + 3; }
function pair(int $n): int { return line($n) + line($n + 1); }
function total(int $count): int
{
    $sum = 0;
    for ($i = 0; $i < $count; ++$i) {
        $sum += line($i & 15);
    }
    return $sum;
}

$calls = (int) $argv[1];
$result = [];
foreach (['rate', 'direct', 'line', 'pair', 0, 1, 16, 128] as $case) {
    foreach ([$calls > 1 ? 1024 : 0, $calls] as $iterations) {
        $sum = 0;
        $start = hrtime(true);
        if ($case === 'rate') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += rate(1); }
        } elseif ($case === 'direct') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += direct(2); }
        } elseif ($case === 'line') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += line(2); }
        } elseif ($case === 'pair') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += pair(2); }
        } else {
            for ($i = 0; $i < $iterations; ++$i) { $sum += total($case); }
        }
        $elapsed = hrtime(true) - $start;
    }
    $result[] = [$case, $sum, $elapsed];
}
echo json_encode($result, JSON_THROW_ON_ERROR);

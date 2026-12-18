<?php
declare(strict_types=1);

function add(int $x, int $y): int { return $x + $y; }

echo PHP_VERSION, ' ', $argv[1], ' ',
    bcadd('99999999999999999999.99', '0.01', 2), ' ',
    add(cal_days_in_month(CAL_GREGORIAN, 2, 2024), 13);
if (($argv[2] ?? '') === 'intl') {
    echo ' ', Normalizer::normalize("e\u{301}");
}
echo "\n";

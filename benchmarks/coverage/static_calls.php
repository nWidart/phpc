<?php
declare(strict_types=1);

namespace Shop;

final class Tariff
{
    public static function line(int $units): int
    {
        return $units * 7 + 3;
    }
}

final class Basket
{
    public static function single(int $units): int
    {
        return \Shop\Tariff::line($units);
    }

    public static function plain(int $count): int
    {
        $sum = 0;
        for ($i = 0; $i < $count; ++$i) {
            $sum += ($i & 15) * 7 + 3;
        }
        return $sum;
    }

    public static function total(int $count): int
    {
        $sum = 0;
        for ($i = 0; $i < $count; ++$i) {
            $sum += \Shop\Tariff::line($i & 15);
        }
        return $sum;
    }
}

$calls = (int) $argv[1];
$result = [];
foreach (['line', 'single', 'plain', 0, 1, 2, 4, 16, 128] as $case) {
    foreach ([$calls > 1 ? 1024 : 0, $calls] as $iterations) {
        $sum = 0;
        $start = hrtime(true);
        if ($case === 'line') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += Tariff::line(2); }
        } elseif ($case === 'single') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += Basket::single(2); }
        } elseif ($case === 'plain') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += Basket::plain(0); }
        } else {
            for ($i = 0; $i < $iterations; ++$i) { $sum += Basket::total($case); }
        }
        $elapsed = hrtime(true) - $start;
    }
    $result[] = [$case, $sum, $elapsed];
}
echo json_encode($result, JSON_THROW_ON_ERROR);

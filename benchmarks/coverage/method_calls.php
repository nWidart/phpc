<?php
declare(strict_types=1);

final class Pricing
{
    public function __construct(private int $rate, private int $fee) {}

    public function rate(): int
    {
        return $this->rate;
    }

    public function line(int $quantity): int
    {
        return $this->rate() * $quantity + $this->fee;
    }

    public function pair(int $quantity): int
    {
        return $this->line($quantity) + $this->line($quantity + 1);
    }

    public function total(int $count): int
    {
        $sum = 0;
        for ($i = 0; $i < $count; ++$i) {
            $sum += $this->line($i & 15);
        }
        return $sum;
    }
}

$pricing = new Pricing(7, 3);
$calls = (int) $argv[1];
$result = [];
foreach (['rate', 'line', 'pair', 0, 1, 16, 128] as $case) {
    foreach ([$calls > 1 ? 1024 : 0, $calls] as $iterations) {
        $sum = 0;
        $start = hrtime(true);
        if ($case === 'rate') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += $pricing->rate(); }
        } elseif ($case === 'line') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += $pricing->line(2); }
        } elseif ($case === 'pair') {
            for ($i = 0; $i < $iterations; ++$i) { $sum += $pricing->pair(2); }
        } else {
            for ($i = 0; $i < $iterations; ++$i) { $sum += $pricing->total($case); }
        }
        $elapsed = hrtime(true) - $start;
    }
    $result[] = [$case, $sum, $elapsed];
}
echo json_encode($result, JSON_THROW_ON_ERROR);

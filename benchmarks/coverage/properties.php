<?php
declare(strict_types=1);

final class Pricing
{
    public function __construct(private int $rate, private int $fee) {}

    public function rate(): int
    {
        return $this->rate;
    }

    public function total(int $count): int
    {
        $sum = 0;
        for ($i = 0; $i < $count; ++$i) {
            $sum += ($i & 15) * $this->rate + $this->fee;
        }
        return $sum;
    }
}

$pricing = new Pricing(7, 3);
$calls = (int) $argv[1];
$result = [];
foreach ([-1, 1, 16, 128] as $count) {
    $sum = 0;
    $warmups = $calls > 1 ? 1024 : 0;
    if ($count === -1) {
        for ($i = 0; $i < $warmups; ++$i) { $pricing->rate(); }
        $start = hrtime(true);
        for ($i = 0; $i < $calls; ++$i) { $sum += $pricing->rate(); }
    } else {
        for ($i = 0; $i < $warmups; ++$i) { $pricing->total($count); }
        $start = hrtime(true);
        for ($i = 0; $i < $calls; ++$i) { $sum += $pricing->total($count); }
    }
    $result[] = [$count, $sum, hrtime(true) - $start];
}
echo json_encode($result, JSON_THROW_ON_ERROR);

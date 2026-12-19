<?php

declare(strict_types=1);

namespace Acme\Money\Formatter;

final class Grouped
{
    public function render(int $minor, array $currency): string
    {
        $places = $currency['places'];
        return number_format($minor / 10 ** $places, $places, ',', '.') . ' ' . $currency['symbol'];
    }
}

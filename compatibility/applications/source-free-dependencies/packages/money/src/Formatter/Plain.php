<?php

declare(strict_types=1);

namespace Acme\Money\Formatter;

final class Plain
{
    public function render(int $minor, array $currency): string
    {
        $places = $currency['places'];
        $amount = $places ? number_format($minor / 10 ** $places, $places, '.', '') : (string) $minor;
        return $currency['symbol'] . ' ' . $amount;
    }
}

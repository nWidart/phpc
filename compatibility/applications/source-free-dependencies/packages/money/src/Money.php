<?php

declare(strict_types=1);

namespace Acme\Money;

final class Money
{
    public function __construct(public readonly int $minor, public readonly string $currency)
    {
        if (!isset(currencies()[$currency])) {
            throw new \DomainException("Unknown currency {$currency}");
        }
    }

    public function format(string $style): string
    {
        // Dynamic class name: resolved by the Composer loader at run time.
        $class = __NAMESPACE__ . '\\Formatter\\' . ucfirst($style);
        $formatter = new $class();
        return $formatter->render($this->minor, currencies()[$this->currency]);
    }
}

<?php

declare(strict_types=1);

namespace Acme\Invoice;

use Acme\Money\Money;

final class Invoice
{
    /** @var list<array{string, int}> */
    private array $lines = [];

    public function __construct(private readonly string $currency)
    {
    }

    // Magic method: every add*() call is dispatched by Zend at run time.
    public function __call(string $name, array $arguments): self
    {
        if (!str_starts_with($name, 'add')) {
            throw new \BadMethodCallException(static::class . "::{$name}()");
        }
        $this->lines[] = [strtolower(substr($name, 3)), ...$arguments];
        return $this;
    }

    public function lines(): array
    {
        return array_map(fn (array $line): array => [$line[0], new Money($line[1], $this->currency)], $this->lines);
    }

    public function total(): Money
    {
        return new Money(array_sum(array_column($this->lines, 1)), $this->currency);
    }
}

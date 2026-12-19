<?php

namespace App;

use Symfony\Contracts\Service\ResetInterface;

// Request-scoped state. The kernel calls reset() between requests.
final class Visits implements ResetInterface
{
    private int $count = 0;

    public function add(): int
    {
        return ++$this->count;
    }

    public function reset(): void
    {
        $this->count = 0;
    }
}

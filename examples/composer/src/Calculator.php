<?php
namespace Demo;

final class Calculator
{
    public static function sum(int|string $a, int $b): int
    {
        // This file uses weak typing, so Zend can coerce a numeric string here.
        return \add($a, $b);
    }
}

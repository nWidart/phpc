<?php
declare(strict_types=1);

// phpc compiles clamp() as one guarded native call. With PHP_INT_MAX the
// checked addition overflows, the guard fails and Zend reruns the body: the
// float sum exceeds 100, so stock PHP and the fallback both return 100.
function clamp(int $a, int $b): int
{
    $s = $a + $b;
    if ($s > 100) {
        return 100;
    }
    return $s;
}

// phpc leaves this ternary in Zend, so it measures an ordinary PHP call.
function sign(int $a, int $b): int
{
    return $a + $b > 0 ? 1 : 0;
}

<?php
declare(strict_types=1);

// A user function with a helper-like name must never be timed.
function phpc_native_0(): void
{
    echo "ok\n";
}

phpc_native_0();

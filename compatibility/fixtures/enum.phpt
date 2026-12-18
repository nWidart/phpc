--TEST--
Backed enum, nullsafe calls, match and defaulting
--FILE--
<?php
enum Route: string {
    case Home = '/';
    case Help = '/help';
    function code(): int {
        return match ($this) {
            self::Home => 1,
            self::Help => 2,
        };
    }
}
foreach (['/help', '/lost', '/'] as $path) {
    echo Route::tryFrom($path)?->code() ?? 0;
}
?>
--EXPECT--
201

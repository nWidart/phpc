--TEST--
Entry constants, reflection source locations and exception line identity
--FILE--
<?php
declare(strict_types=1);
function quotient(int $x, int $y): int {
    return intdiv($x, $y);
}
$fn = new ReflectionFunction('quotient');
echo __DIR__, "\n", __FILE__, "\n", $fn->getFileName(), ':', $fn->getStartLine(), "\n";
try {
    quotient(9, 0);
} catch (DivisionByZeroError $e) {
    echo $e->getFile(), ':', $e->getLine();
}
foreach (['PHP_SELF', 'SCRIPT_NAME', 'SCRIPT_FILENAME', 'PATH_TRANSLATED'] as $name) {
    if (($_SERVER[$name] ?? null) !== __FILE__) {
        throw new RuntimeException("unexpected $name");
    }
}
?>
--EXPECTF--
%s
%s/paths.php
%s/paths.php:3
%s/paths.php:4

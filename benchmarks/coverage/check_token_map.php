<?php declare(strict_types=1);

use PhpParser\Error;
use PhpParser\Lexer;
use PhpParser\Node\Expr\BinaryOp\Plus;
use PhpParser\Node\Stmt\Echo_;
use PhpParser\Node\Stmt\Function_;
use PhpParser\Parser\Php7;
use PhpParser\Parser\Php8;
use PhpParser\ParserAbstract;

// Compare stdout from stock and staged builds on the same PHP version.
// Token IDs vary across PHP versions. The map digest includes insertion order.
if ($argc !== 2 || !str_starts_with($argv[1], '/') || !is_file($argv[1])) {
    fwrite(STDERR, "Run with an absolute path to vendor/autoload.php\n");
    exit(2);
}
require $argv[1];

$source = <<<'CODE'
<?php
function total(array $prices): int {
    $sum = 0;
    foreach ($prices as $price) {
        $sum += $price;
    }
    return $sum;
}
CODE;

$property = new ReflectionProperty(ParserAbstract::class, 'phpTokenToSymbol');
$invalid = new ReflectionProperty(ParserAbstract::class, 'invalidSymbol');
foreach ([Php7::class => 174, Php8::class => 175] as $grammar => $expectedCount) {
    // The constructor builds the map once. Read that actual result without
    // invoking createTokenMap a second time.
    $parser = new $grammar(new Lexer());
    $map = $property->getValue($parser);
    $limit = $invalid->getValue($parser);
    if (count($map) !== $expectedCount || ($map[0] ?? null) !== 0 || isset($map[T_OPEN_TAG])
        || !isset($map[T_OPEN_TAG_WITH_ECHO], $map[T_ECHO], $map[T_CLOSE_TAG], $map[ord(';')])
        || $map[T_OPEN_TAG_WITH_ECHO] !== $map[T_ECHO] || $map[T_CLOSE_TAG] !== $map[ord(';')]) {
        throw new RuntimeException("Unexpected token map for $grammar");
    }
    foreach ($map as $token => $symbol) {
        if (!is_int($token) || !is_int($symbol) || $symbol < 0 || $symbol >= $limit) {
            throw new RuntimeException("Invalid entry in $grammar");
        }
    }

    $tree = $parser->parse($source);
    if (count($tree) !== 1 || !$tree[0] instanceof Function_ || $tree[0]->name->toString() !== 'total') {
        throw new RuntimeException("Unexpected function tree for $grammar");
    }
    try {
        $parser->parse("<?php\nfunction broken( {");
        throw new RuntimeException("$grammar accepted invalid syntax");
    } catch (Error $error) {
        if ($error->getStartLine() !== 2) {
            throw $error;
        }
        $failure = $error->getMessage();
    }

    $recovered = $parser->parse('<?= $amount + 11 ?>');
    if (count($recovered) !== 1 || !$recovered[0] instanceof Echo_
        || !$recovered[0]->exprs[0] instanceof Plus || $property->getValue($parser) !== $map) {
        throw new RuntimeException("$grammar failed to recover");
    }
    echo json_encode([
        'grammar' => $grammar,
        'entries' => count($map),
        'map_sha256' => hash('sha256', serialize($map)),
        'error' => $failure,
        'trees_sha256' => hash('sha256', json_encode([$tree, $recovered], JSON_THROW_ON_ERROR)),
    ], JSON_THROW_ON_ERROR), "\n";
}

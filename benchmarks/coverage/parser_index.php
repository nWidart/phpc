<?php declare(strict_types=1);

use PhpParser\Node\Stmt\ClassMethod;
use PhpParser\NodeFinder;
use PhpParser\Parser;
use PhpParser\ParserAbstract;
use PhpParser\ParserFactory;

require __DIR__.'/vendor/autoload.php';
require __DIR__.'/ParserAbstract.php';

if ($argc !== 4 || !in_array($argv[1], ['construct', 'fresh', 'reuse'], true)
    || (string) (int) $argv[2] !== $argv[2] || (int) $argv[2] < 1
    || (string) (int) $argv[3] !== $argv[3] || (int) $argv[3] < 0) {
    fwrite(STDERR, "Usage: main.php <construct|fresh|reuse> <iterations> <warmup>\n");
    exit(2);
}
$mode = $argv[1];
$iterations = (int) $argv[2];
$warmup = (int) $argv[3];

function indexMethods(array $sources, ?Parser $shared): array
{
    $finder = new NodeFinder();
    $index = [];
    foreach ($sources as $file => $source) {
        $parser = $shared ?? (new ParserFactory())->createForHostVersion();
        $tree = $parser->parse($source);
        foreach ($finder->findInstanceOf($tree, ClassMethod::class) as $method) {
            if ($method->isPublic()) {
                $index[] = [$file, $method->name->toString(), $method->getStartLine()];
            }
        }
        unset($parser, $tree);
    }
    return $index;
}

if ($mode === 'construct') {
    $files = 0;
    for ($i = 0; $i < $warmup; ++$i) {
        (new ParserFactory())->createForHostVersion();
    }
    $start = hrtime(true);
    for ($i = 0; $i < $iterations; ++$i) {
        $parser = (new ParserFactory())->createForHostVersion();
    }
    $ns = hrtime(true) - $start;

    // Read the last map outside the timer. Release its extra reference before
    // timing the last destructor, so all iterations pay for their own cleanup.
    $result = (new ReflectionProperty(ParserAbstract::class, 'phpTokenToSymbol'))->getValue($parser);
    $count = count($result);
    if ($count !== 175 || $result[T_OPEN_TAG_WITH_ECHO] !== $result[T_ECHO]) {
        throw new RuntimeException('Unexpected PHP 8 token map');
    }
    $checksum = hash('sha256', serialize($result));
    unset($result);
    $start = hrtime(true);
    unset($parser);
    $ns += hrtime(true) - $start;
} else {
    // The driver sends the same sorted source texts to every runtime.
    $sources = json_decode(stream_get_contents(STDIN), false, 512, JSON_THROW_ON_ERROR);
    if (!is_array($sources) || !$sources) {
        throw new InvalidArgumentException('Expected a nonempty JSON list of PHP sources');
    }
    foreach ($sources as $source) {
        if (!is_string($source)) {
            throw new InvalidArgumentException('Expected a PHP source string');
        }
    }
    $files = count($sources);
    $shared = $mode === 'reuse' ? (new ParserFactory())->createForHostVersion() : null;
    $result = null;
    for ($i = -$warmup; $i < $iterations; ++$i) {
        if ($i === 0) {
            $start = hrtime(true);
        }
        $index = indexMethods($sources, $shared);
        $result ??= $index;
        if ($index !== $result) {
            throw new RuntimeException('Public method index changed across iterations');
        }
    }
    $ns = hrtime(true) - $start;
    $count = count($result);
    $checksum = hash('sha256', serialize($result));
}

echo json_encode(compact('ns', 'checksum', 'count', 'files'), JSON_THROW_ON_ERROR), "\n";

<?php
// The archive index uses short whitespace-free module names. Treat unfamiliar
// PHP-bearing resources as blockers instead of copying source into the binary.
function classify(string $path, string $entry, bool $explicit): string
{
    if (strpbrk($path, "\n\r") !== false || strlen($path) >= 1024) {
        return 'unsupported virtual path';
    }
    if (str_ends_with(strtolower($path), '.blade.php')) {
        return 'Blade template requires precompilation';
    }
    $bytes = file_get_contents($path);
    if ($explicit && !preg_match('/\A(?:\#\![^\n]*\n)?\s*<\?php(?:\s|$)/i', $bytes)) {
        return 'explicit module must start with PHP code or a shebang followed by PHP';
    }
    if (!$explicit && $path !== $entry && !preg_match('/\.(?:php[0-9]*|phtml|inc)$/iD', $path)) {
        if (stripos($bytes, '<?php') !== false || str_contains($bytes, '<?=')) {
            return 'PHP tag in an unclassified resource';
        }
        return 'resource';
    }
    if (!preg_match('~^[-a-zA-Z0-9_./@]+$~D', $path) || str_contains($path, '..')) {
        return 'unsupported VM module name';
    }
    try {
        foreach (@PhpToken::tokenize($bytes, TOKEN_PARSE) as $token) {
            if ($token->id === T_HALT_COMPILER) return '__halt_compiler requires original bytes';
        }
    } catch (ParseError $e) {
        return 'cannot parse with packaging PHP at line '.$e->getLine();
    }
    return 'module';
}

$result = [];
foreach (array_slice($argv, 3) as $i => $path) {
    $result[] = classify($path, $argv[1], $argv[2][$i] === '1');
}
echo json_encode($result, JSON_THROW_ON_ERROR);

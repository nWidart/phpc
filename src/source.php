<?php
// The archive index uses short whitespace-free module names. Treat unfamiliar
// PHP-bearing resources as blockers instead of copying source into the binary.
function classify(string $path, string $entry): string
{
    if (strpbrk($path, "\n\r") !== false || strlen($path) >= 1024) {
        return 'unsupported virtual path';
    }
    if (str_ends_with(strtolower($path), '.blade.php')) {
        return 'Blade template requires precompilation';
    }
    $bytes = file_get_contents($path);
    if ($path !== $entry && !preg_match('/\.(?:php[0-9]*|phtml|inc)$/iD', $path)) {
        if (stripos($bytes, '<?php') !== false || str_contains($bytes, '<?=')) {
            return 'PHP tag in an unclassified resource';
        }
        return 'resource';
    }
    if (!preg_match('~^[-a-zA-Z0-9_./@]+$~D', $path) || str_contains($path, '..')) {
        return 'unsupported VM module name';
    }
    try {
        foreach (PhpToken::tokenize($bytes, TOKEN_PARSE) as $token) {
            if ($token->id === T_HALT_COMPILER) return '__halt_compiler requires original bytes';
        }
    } catch (ParseError $e) {
        return 'cannot parse with packaging PHP at line '.$e->getLine();
    }
    return 'module';
}

echo json_encode(array_map(fn ($path) => classify($path, $argv[1]), array_slice($argv, 2)), JSON_THROW_ON_ERROR);

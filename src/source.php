<?php
// The archive index uses short whitespace-free module names. Treat unfamiliar
// PHP-bearing resources as blockers instead of copying source into the binary.
function classify(string $path, string $entry, string $mode, string $prepared): string
{
    if (strpbrk($path, "\n\r") !== false || strlen($path) >= 1024) {
        return 'unsupported virtual path';
    }
    $template = $mode === '2';
    $explicit = $mode === '1';
    if (!$template && str_ends_with(strtolower($path), '.blade.php')) {
        return 'Blade template requires precompilation';
    }
    if (!$template && preg_match('/\.(twig|tpl)$/iD', $path)) {
        return 'template requires precompilation';
    }
    $bytes = file_get_contents($template ? $prepared.'/'.$path : $path);
    if ($explicit && !preg_match('/\A(?:\#\![^\n]*\n)?\s*<\?php(?:\s|$)/i', $bytes)) {
        return 'explicit module must start with PHP code or a shebang followed by PHP';
    }
    if (!$template && !$explicit && $path !== $entry && !preg_match('/\.(?:php[0-9]*|phtml|inc)$/iD', $path)) {
        // Any <? can open PHP with short_open_tag enabled, even in XML or binary data.
        if (str_contains($bytes, '<?')) {
            return 'PHP tag in an unclassified resource';
        }
        return 'resource';
    }
    if (!preg_match('~^[-a-zA-Z0-9_./@]+$~D', $path) || str_contains($path, '..')) {
        return 'unsupported VM module name';
    }
    $php = false;
    try {
        foreach (@PhpToken::tokenize($bytes, TOKEN_PARSE) as $token) {
            if ($token->is([T_OPEN_TAG, T_OPEN_TAG_WITH_ECHO])) $php = true;
            if ($token->id === T_HALT_COMPILER) return '__halt_compiler requires original bytes';
        }
    } catch (ParseError $e) {
        return 'cannot parse with packaging PHP at line '.$e->getLine();
    }
    if ($template && !$php) return 'compiled template must contain PHP';
    return 'module';
}

$result = [];
foreach (array_slice($argv, 4) as $i => $path) {
    $result[] = classify($path, $argv[1], $argv[2][$i], $argv[3]);
}
echo json_encode($result, JSON_THROW_ON_ERROR);

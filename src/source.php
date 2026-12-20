<?php
// Reviewed private Composer resources from the Laravel and Symfony locks in examples/frameworks,
// plus symfony/routing v7.4.27 from the app-baseline Symfony fixture.
// The XML declarations, stylesheet instruction and JS literals contain no PHP.
// Keep the original bytes. A new path or different contents require fresh review.
// A path lists every reviewed version of its bytes.
const REVIEWED_RESOURCES = [
    'vendor/guzzlehttp/guzzle/UPGRADING.md'
        => ['dca65bcca2773312fcc18f6221c65ff6558cfece463767547cf20384cfabdbc6'],
    'vendor/laravel/framework/src/Illuminate/Foundation/resources/exceptions/renderer/dist/scripts.js'
        => ['34fa0f2e4c49f0e60cc7fe027f5945fb2924016e2cc144ed628a00bab53f49e8'],
    'vendor/symfony/dependency-injection/Loader/schema/dic/services/services-1.0.xsd'
        => ['274ce2e2da41868cfe108b1563c2a066f5d178134a4fabc08b4f05a0b092d80c'],
    'vendor/symfony/routing/Loader/schema/routing/routing-1.0.xsd'
        => [
            // v8.2.1, Laravel lock.
            '68200e8c531842780cb837348f9d1d78b33834e739c63839b6a7a0271547f40b',
            // v7.4.27: the same schema without the two "firewall" attributes.
            '8d3ee8884b10f842dc0f4bb8f130de22f1e22414f98ebb49dc9a2c61b51b5860',
        ],
    'vendor/symfony/translation/Resources/schemas/xliff-core-1.2-subset.xsd'
        => ['bb524821b976d8e83793fc94f6da8a1f4c51718ab7892efaf2d266549a3af9c1'],
    'vendor/symfony/translation/Resources/schemas/xliff-core-1.2-transitional.xsd'
        => ['9a62c9029ca54f3d4f3e6d1cd3d5cf4decb533b645e5d780d824e326c1ec405f'],
    'vendor/symfony/translation/Resources/schemas/xliff-core-2.0.xsd'
        => ['86869fdd384cc4c0bfda9097ded6b2058ccdc027973d5ce6177fceac17e96f89'],
    'vendor/symfony/translation/Resources/schemas/xliff-core-2.2.xsd'
        => ['cb614753aa0bdf8aefde0a2440c2dcee266525120fb99f0c6ddc0558953eefe7'],
    'vendor/symfony/translation/Resources/schemas/xml.xsd'
        => ['4811c301144dd763dca0cd9f8d0b4029c0a4ad1d84c73132c2531ec5f06ac340'],
];

// The compiler prepends src/halt.php. Tests run this file directly.
if (!function_exists('phpc_halt_refusal')) require __DIR__.'/halt.php';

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
        if (str_contains($bytes, '<?') && (
            !in_array(hash('sha256', $bytes), REVIEWED_RESOURCES[$path] ?? [], true)
        )) {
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
            // Precompiled templates never carry a payload contract.
            if ($token->id === T_HALT_COMPILER && $template) {
                return '__halt_compiler requires original bytes';
            }
        }
    } catch (ParseError $e) {
        return 'cannot parse with packaging PHP at line '.$e->getLine();
    }
    if ($template && !$php) return 'compiled template must contain PHP';
    // Source-free builds omit the bytes after __halt_compiler().
    if (($refusal = phpc_halt_refusal($bytes)) !== null) {
        return "__halt_compiler payload requires original bytes: $refusal may read it";
    }
    return 'module';
}

$result = [];
foreach (array_slice($argv, 4) as $i => $path) {
    $result[] = classify($path, $argv[1], $argv[2][$i], $argv[3]);
}
echo json_encode($result, JSON_THROW_ON_ERROR);

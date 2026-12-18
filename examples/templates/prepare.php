<?php
declare(strict_types=1);

// Separate trusted build step. The adapter may bootstrap application code.
if ($argc !== 5) {
    fwrite(STDERR, "Usage: php prepare.php PROJECT AUDIT_JSON ADAPTER_PHP NEW_DIRECTORY\n");
    exit(2);
}
$root = realpath($argv[1]);
$audit = json_decode(file_get_contents($argv[2]), true, 512, JSON_THROW_ON_ERROR);
$adapter = realpath($argv[3]);
$parent = realpath(dirname($argv[4]));
if (!$root || !is_file($root.'/composer.json') || !$adapter || !$parent ||
    str_starts_with($parent.'/', $root.'/') || !is_array($audit['plan']['blocked'] ?? null)) {
    throw new RuntimeException('Expected a project, its audit, a trusted adapter and an output outside the project');
}
$out = $parent.'/'.basename($argv[4]);
if (!mkdir($out, 0700)) {
    throw new RuntimeException("Cannot create $out");
}
$plan = $audit['plan'];
$policy = ['exclude' => $plan['excluded'], 'templates' => []];
// Preserve the reviewed extensionless commands and exclusions from the audit.
$policy['modules'] = array_values(array_filter($plan['modules'], static fn ($path) =>
    $path !== $audit['entry'] && pathinfo($path, PATHINFO_EXTENSION) === ''));
$compile = (static fn (string $file, string $root) => require $file)($adapter, $root);
foreach ($plan['blocked'] as $path => $reason) {
    $source = $root.'/'.$path;
    if (!preg_match('~^[-a-zA-Z0-9_./@]+\.(?:blade\.php|twig|tpl)$~D', $path) ||
        realpath($source) !== $source || !is_file($source)) {
        throw new RuntimeException("Unresolved input $path ($reason)");
    }
    $bytes = file_get_contents($source);
    try {
        $php = $compile($path, $bytes);
    } catch (Throwable $e) {
        fwrite(STDERR, "$path: ".$e->getMessage()."\n");
        exit(1);
    }
    if (!is_string($php) || str_contains($php, $root.'/')) {
        throw new RuntimeException("Invalid output or embedded build path for $path");
    }
    $hash = hash('sha256', $php);
    if (file_put_contents("$out/$hash.php", $php) !== strlen($php)) {
        throw new RuntimeException("Failed to store compiled view $path");
    }
    $policy['templates'][] = ['path' => $path, 'source_sha256' => hash('sha256', $bytes), 'compiled_sha256' => $hash];
}
$json = json_encode($policy, JSON_THROW_ON_ERROR | JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES)."\n";
if (file_put_contents("$out/policy.json", $json) !== strlen($json)) {
    throw new RuntimeException('Failed to write template policy');
}
echo count($policy['templates']), " templates prepared\n";

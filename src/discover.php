<?php
// Run with php -n. Inspect data and tokens only, never load the project's PHP.
declare(strict_types=1);

function metadata(string $path): array {
    if (!is_file($path) || is_link($path)) {
        throw new RuntimeException("missing or linked metadata: $path");
    }
    return json_decode(file_get_contents($path), true, 512, JSON_THROW_ON_ERROR);
}

function relative(string $path): string {
    if (str_starts_with($path, '/') || str_contains($path, '\\') || str_contains($path, ':')) {
        throw new RuntimeException("expected a relative project path: $path");
    }
    $parts = [];
    foreach (explode('/', $path) as $part) {
        if ($part === '' || $part === '.') continue;
        if ($part === '..') {
            if (!$parts) throw new RuntimeException("path escapes project: $path");
            array_pop($parts);
        } else {
            $parts[] = $part;
        }
    }
    return implode('/', $parts);
}

function excluded(string $path): bool {
    return preg_match('~(^|/)(\.env[^/]*|\.git|\.svn|\.hg|auth\.json|\.npmrc|\.DS_Store|[^/]*\.(pem|key|p12|pfx|sqlite|log))(/|$)~i', $path)
        || preg_match('~^(storage|bootstrap/cache|node_modules|\.phpunit\.cache)(/|$)~i', $path);
}

function checkPath(string $file): void {
    if ($file === '' || excluded($file)) throw new RuntimeException("excluded path: $file");
    $path = '';
    foreach (explode('/', $file) as $part) {
        $path = ltrim("$path/$part", '/');
        if (is_link($path)) throw new RuntimeException("symlink not supported: $path");
    }
    if (!file_exists($file)) throw new RuntimeException("unresolved file: $file");
}

function addFile(string $file): void {
    global $entry, $files, $queue, $policyModules, $scanned;
    $file = relative($file);
    $known = isset($files[$file]);
    if (!$known) {
        checkPath($file);
        if (!is_file($file)) throw new RuntimeException("expected regular file: $file");
        $files[$file] = true;
    }
    if ($policyModules !== null) {
        // Files added for a resource policy, and every file they reach by a
        // literal include, are scanned whenever the audit will compile them.
        // This covers vendor paths, numbered PHP suffixes, extensionless
        // policy modules and inventoried files automatic discovery never
        // scanned. Each file is scanned once, so cycles end.
        if (!isset($scanned[$file]) && !str_ends_with(strtolower($file), '.blade.php') &&
            (preg_match('/\.(?:php[0-9]*|phtml|inc)$/iD', $file) || isset($policyModules[$file]))) {
            $scanned[$file] = true;
            $queue[] = $file;
        }
        return;
    }
    if ($known) return;
    if (!str_starts_with($file, 'vendor/') && !str_ends_with($file, '.blade.php') &&
        (preg_match('/\.(php|phtml|inc)$/iD', $file) || $file === $entry)) {
        $queue[] = $file;
    }
}

// Even a file with a documentation suffix may be required as PHP.
function addCode(string $file): void {
    global $requiredCode;
    addFile($file);
    $requiredCode[relative($file)] = true;
}

// Policy paths name one existing file each, spelled exactly as on disk, that
// automatic discovery missed. Never expand a directory, pattern or alias.
function addExplicit(string $file): void {
    global $files;
    if ($file === '' || relative($file) !== $file || strpbrk($file, "*?[]{}") !== false) {
        throw new RuntimeException("expected an exact project-relative file: $file");
    }
    if (isset($files[$file])) {
        throw new RuntimeException("already discovered, remove it from include: $file");
    }
    checkPath($file);
    $dir = '.';
    foreach (explode('/', $file) as $part) {
        if (!in_array($part, scandir($dir), true)) {
            throw new RuntimeException("spelling differs from the file on disk: $file");
        }
        $dir .= "/$part";
    }
    addFile($file);
}

function tree(string $dir, bool $assets, bool $views = false): void {
    $dir = relative($dir);
    checkPath($dir);
    if (is_file($dir)) {
        addFile($dir);
        return;
    }
    foreach (new DirectoryIterator($dir) as $child) {
        $file = $child->getPathname();
        if ($child->isDot() || excluded($file)) continue;
        if ($child->isLink()) throw new RuntimeException("symlink not supported: $file");
        if ($child->isDir()) tree($file, $assets, $views);
        elseif ($assets || preg_match('/\.(php|inc)$/i', $file) ||
                ($views && preg_match('/\.(phtml|tpl|twig)$/i', $file))) addFile($file);
    }
}

// Recognize the common rooted include idioms without evaluating expressions.
function includePaths(string $path, array $tokens): Generator {
    foreach ($tokens as $i => $token) {
        if (!$token->is([T_REQUIRE, T_REQUIRE_ONCE, T_INCLUDE, T_INCLUDE_ONCE])) continue;
        $line = "$path:$token->line";
        $j = $i + 1;
        $text = static fn($k) => $tokens[$k]->text ?? '';
        if ($text($j) === '(') ++$j;
        $base = dirname($path);
        if (($tokens[$j]->id ?? 0) === T_DIR) {
            ++$j;
        } elseif (in_array($text($j), ['dirname', '\dirname'], true) &&
                  $text($j+1) === '(' && ($tokens[$j+2]->id ?? 0) === T_DIR && $text($j+3) === ')') {
            $base .= '/..';
            $j += 4;
        } else {
            yield $line => null;
            continue;
        }
        $literal = $text($j+1);
        if ($text($j) !== '.' || ($tokens[$j+1]->id ?? 0) !== T_CONSTANT_ENCAPSED_STRING ||
            !in_array($text($j+2), [';', ')', ','], true) ||
            !preg_match('~^([\'"])(/[-a-zA-Z0-9_./ ]+)\1$~D', $literal, $match)) {
            yield $line => null;
            continue;
        }
        yield $line => $base . $match[2];
    }
}

function includes(string $path): void {
    global $warnings, $scanned;
    $scanned[$path] = true;
    $bytes = file_get_contents($path);
    // Scanner warnings belong to the script when PHP loads it.
    $tokens = array_values(array_filter(@PhpToken::tokenize($bytes),
        static fn($t) => !$t->isIgnorable()));
    foreach (includePaths($path, $tokens) as $line => $target) {
        if ($target === null) {
            $warnings[] = "$line unresolved include expression";
            continue;
        }
        try {
            addCode($target);
        } catch (Throwable $e) {
            throw new RuntimeException("$line " . $e->getMessage());
        }
    }
}

try {
    $entry = $argv[1];
    if (($argv[2] ?? '') === 'explicit') {
        $files = array_fill_keys(array_slice($argv, 3), true);
        echo json_encode(modulePriorities($entry, $files, [], [], []), JSON_THROW_ON_ERROR);
        exit;
    }
    $budget = ($argv[3] ?? '') === 'budget';
    // A resource policy's additions: exact paths to include, and the policy's
    // extensionless modules so an included script is scanned like PHP.
    $additions = json_decode($argv[4] ?? '{"include":[],"modules":[]}', true, 3, JSON_THROW_ON_ERROR);
    $included = $additions['include'];
    $policyModules = null;
    $scanned = [];
    $files = $queue = $warnings = $packages = $providers = [];
    $requiredCode = $extensions = $declaredEager = [];
    // Only authorize real package roots that pass the install-path checks below.
    $selection = getenv('PHPC_NATIVE_VENDOR');
    $native = $installedPackages = [];
    if ($selection !== false) {
        $native = explode(',', $selection);
        if (count($native) !== count(array_unique($native))) {
            throw new RuntimeException('PHPC_NATIVE_VENDOR contains a duplicate package');
        }
    }
    addCode($entry);
    addFile('composer.json');
    $root = metadata('composer.json');
    foreach (['http-basic','bearer','github-oauth','gitlab-oauth','gitlab-token','bitbucket-oauth'] as $auth) {
        if (isset($root['config'][$auth])) {
            throw new RuntimeException("move Composer $auth credentials outside the project before packaging");
        }
    }
    if (($root['config']['vendor-dir'] ?? 'vendor') !== 'vendor') {
        throw new RuntimeException('only the default vendor directory is supported');
    }
    addFile('vendor/autoload.php');
    foreach (['ClassLoader.php', 'autoload_real.php', 'autoload_static.php'] as $name) {
        addFile("vendor/composer/$name");
    }
    foreach (new DirectoryIterator('vendor/composer') as $file) {
        if ($file->isFile() && in_array($file->getExtension(), ['json','php'], true)) {
            addFile($file->getPathname());
        }
    }
    // Include the complete installation, including providers, replacements,
    // transitive packages and their resources. Never execute Composer plugins.
    $installed = 'vendor/composer/installed.json';
    $installation = is_file($installed) ? metadata($installed) : ['packages' => []];
    $records = $installation['packages'];
    if (($argv[2] ?? '') === 'web') {
        foreach (array_merge([$root], $records) as $metadata) {
            array_walk_recursive($metadata, static function ($value) {
                if (is_string($value) && preg_match('~https?://[^/\s]+@~i', $value)) {
                    throw new RuntimeException('move URL credentials out of Composer metadata before packaging');
                }
            });
        }
        if (!isset($files['vendor/composer/autoload_files.php']) &&
            str_contains(file_get_contents('vendor/composer/autoload_static.php'), 'public static $files =')) {
            throw new RuntimeException('missing vendor/composer/autoload_files.php');
        }
        $platform = 'vendor/composer/platform_check.php';
        if (isset($files[$platform]) &&
            preg_match('/PHP_VERSION_ID >= (\d+)/', file_get_contents($platform), $match) &&
            PHP_VERSION_ID < (int)$match[1]) {
            throw new RuntimeException('installed packages require a newer PHP version than the phpc SDK');
        }
    }
    if (($argv[2] ?? '') === 'web' && ($installation['dev'] ?? false)) {
        // Keep the installed development tree intact, including root mappings
        // which may never appear in an unoptimized generated class map.
        $root['require'] = ($root['require'] ?? []) + ($root['require-dev'] ?? []);
        $root['autoload'] = array_merge_recursive($root['autoload'] ?? [], $root['autoload-dev'] ?? []);
        if ($installation['dev-package-names'] ?? []) {
            $warnings[] = 'including installed development packages; use a separate composer install --no-dev checkout for production';
        }
    }
    foreach (array_merge([$root], $records) as $package) {
        $providers[$package['name'] ?? '__root__'] = true;
        foreach (['provide','replace'] as $field) {
            foreach ($package[$field] ?? [] as $name => $_) $providers[$name] = true;
        }
    }
    foreach (array_merge([$root], $records) as $index => $package) {
        $name = $package['name'] ?? '__root__';
        foreach ($package['require'] ?? [] as $required => $_) {
            if (str_contains($required, '/') && !isset($providers[$required])) {
                throw new RuntimeException("unresolved dependency: $name requires $required");
            }
            if (str_starts_with($required, 'ext-')) {
                $ext = substr($required, 4);
                if (extension_loaded($ext) || !isset($providers[$required])) {
                    $extensions[$ext][] = $name;
                    if (!extension_loaded($ext)) {
                        $warnings[] = "$name requires unavailable $required under php -n";
                    }
                }
            }
        }
        $base = '';
        if ($index !== 0) {
            $packages[] = $name;
            if (($package['type'] ?? '') === 'metapackage') continue;
            $base = relative('vendor/composer/' . ($package['install-path'] ?? "../$name"));
            if ($base !== "vendor/$name" || !preg_match('~^[-a-zA-Z0-9_.]+/[-a-zA-Z0-9_.]+$~D', $name)) {
                throw new RuntimeException("unsupported installation path for $name");
            }
            $installedPackages[] = $name;
            tree($base, true);
            $base .= '/';
        }
        $autoload = $package['autoload'] ?? [];
        foreach ($autoload['files'] ?? [] as $file) {
            addCode($base . $file);
            if ($budget) $declaredEager[relative($base . $file)] = true;
        }
        if ($index !== 0) continue;
        foreach (['psr-4', 'psr-0'] as $type) {
            foreach ($autoload[$type] ?? [] as $paths) {
                foreach ((array)$paths as $path) tree($path, false);
            }
        }
        foreach ($autoload['classmap'] ?? [] as $path) tree($path, false);
    }
    // Validate Composer 2's generated maps as data. This also catches
    // missing class files when the enclosing package directory still exists.
    $classes = $eager = $classMap = [];
    foreach (['autoload_files.php','autoload_classmap.php'] as $map) {
        $path = "vendor/composer/$map";
        if (!isset($files[$path])) continue;
        foreach (file($path) as $i => $line) {
            if (!str_contains($line, '=>')) continue;
            if (preg_match('~=> \$(vendorDir|baseDir) \. \'/([^\'\\\\]+)\',\s*$~D', $line, $match)) {
                $mapped = ($match[1] === 'vendorDir' ? 'vendor/' : '') . $match[2];
                // A bare dump-autoload can advertise this class before the
                // first install has created Composer's own package metadata.
                if (!$records && $mapped === 'vendor/composer/InstalledVersions.php'
                    && !is_file($mapped)) {
                    $warnings[] = "unresolved optional $mapped (run composer install)";
                    continue;
                }
                addCode($mapped);
                $mapped = relative($mapped);
                if (($budget || ($argv[2] ?? '') === 'reachability') && $map === 'autoload_classmap.php' &&
                    preg_match("~^\\s*'([^']+)' =>~", $line, $key)) {
                    $classMap[str_replace('\\\\', '\\', $key[1])] = $mapped;
                }
                if ($map === 'autoload_files.php') $eager[$mapped] = true;
                elseif (str_starts_with($mapped, 'vendor/') && !str_starts_with($mapped, 'vendor/composer/')) {
                    $classes[$mapped] = true;
                }
            } else {
                $warnings[] = $path . ':' . ($i+1) . ' unresolved autoload mapping';
            }
        }
    }
    if (str_contains(file_get_contents('vendor/composer/autoload_real.php'), '/platform_check.php')) {
        addFile('vendor/composer/platform_check.php');
    }
    foreach (['bootstrap','app','routes','config','lang','resources/lang'] as $dir) {
        if (is_dir($dir)) tree($dir, in_array($dir, ['lang','resources/lang'], true));
    }
    foreach (['resources/views', 'views', 'templates'] as $dir) {
        if (is_dir($dir)) tree($dir, false, true);
    }
    while ($queue) includes(array_pop($queue));
    // Apply the reviewed additions after automatic discovery so a conflict
    // with any discovered path fails, then follow their literal includes.
    if (count($included) !== count(array_unique($included))) {
        throw new RuntimeException('duplicate include path in resource policy');
    }
    if ($included) $policyModules = array_fill_keys($additions['modules'], true);
    foreach ($included as $file) {
        try {
            addExplicit($file);
        } catch (Throwable $e) {
            throw new RuntimeException('resource policy include: ' . $e->getMessage());
        }
    }
    while ($queue) includes(array_pop($queue));
    foreach ($native as $name) {
        if (!in_array($name, $installedPackages, true)) {
            throw new RuntimeException("PHPC_NATIVE_VENDOR expected an installed package, got '$name'");
        }
    }
    ksort($files);
    sort($packages);
    sort($warnings);
    sort($included);
    $report = ['entry'=>$entry, 'included'=>$included, 'packages'=>$packages, 'native_packages'=>$native, 'files'=>array_keys($files),
                      'required_code'=>array_keys($requiredCode), 'extensions'=>(object)$extensions,
                      'vendor_classes'=>array_keys(array_diff_key($classes, $eager)),
                      'warnings'=>$warnings];
    if (($argv[2] ?? '') === 'reachability') {
        $report['reachability'] = reachability($entry, $files, $root, $records, $eager, $classMap);
    }
    if ($budget) {
        $report['priorities'] = modulePriorities($entry, $files, $eager + $declaredEager, $classMap, psrPrefixes($root, $records));
    }
    echo json_encode($report, JSON_THROW_ON_ERROR);
} catch (Throwable $error) {
    fwrite(STDERR, $error->getMessage() . PHP_EOL);
    exit(1);
}

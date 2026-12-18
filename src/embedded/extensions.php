<?php
// Run with the complete build-time CLI. Inspect tokens without running the app.
[$files, $requirements, $manual] = json_decode(stream_get_contents(STDIN), true, 512, JSON_THROW_ON_ERROR);
$available = $symbols = $dependencies = [];
foreach (get_loaded_extensions() as $extension) {
    $ref = new ReflectionExtension($extension);
    $name = strtolower($extension);
    $available[$name] = true;
    foreach ([$ref->getClassNames(), get_extension_funcs($extension) ?: [], array_keys($ref->getConstants())] as $group) {
        foreach ($group as $symbol) $symbols[strtolower($symbol)][$name] = true;
    }
    foreach ($ref->getDependencies() as $dependency => $kind) {
        if ($kind === 'Required') $dependencies[$name][] = strtolower($dependency);
    }
}
// mysqlnd uses the PHP OpenSSL stream transport for encrypted connections.
if (isset($available['mysqlnd'])) $dependencies['mysqlnd'][] = 'openssl';

// Intrinsic PHP modules and the minimum runtime used by phpc.
$selected = array_fill_keys(['date','pcre','hash','json','standard','spl','random','reflection'], true);
$missing = [];
foreach ($manual as $name) $requirements[$name][] = '--extension';
foreach ($requirements as $name => $reasons) {
    $name = strtolower($name);
    if ($name === 'core' || $name === 'zend-opcache') continue;
    if (!isset($available[$name])) {
        $missing[] = implode(', ', $reasons)." requires unavailable ext-$name";
    } else {
        $selected[$name] = true;
    }
}
if ($missing) {
    fwrite(STDERR, implode("\n", $missing));
    exit(1);
}

$dynamicPdo = false;
foreach ($files as $file) {
    $bytes = file_get_contents($file);
    if ($bytes === false) exit(1);
    $last = $previous = $third = $fourth = '';
    // Leave compiler diagnostics for OPcache to replay on first load.
    foreach (@PhpToken::tokenize($bytes) as $token) {
        if ($token->isIgnorable()) continue;
        $word = strtolower(ltrim($token->text, '\\'));
        // Inspect only the driver. Never echo connection strings (credentials).
        if ($last === '(' && (($previous === 'pdo' && $third === 'new') ||
                ($previous === 'connect' && $third === '::' && $fourth === 'pdo'))) {
            if ($token->id === T_CONSTANT_ENCAPSED_STRING &&
                preg_match('/^[a-z][a-z0-9_]*(?=:)/', substr($word, 1), $match) &&
                $match[0] !== 'uri') {
                $driver = $match[0];
                if (!in_array($driver, PDO::getAvailableDrivers(), true)) {
                    fwrite(STDERR, "unsupported PDO driver $driver in target SDK (ext-pdo_$driver)");
                    exit(1);
                }
                $selected["pdo_$driver"] = true;
            } else {
                $dynamicPdo = true;
            }
        }
        if ($token->is([T_STRING, T_NAME_QUALIFIED, T_NAME_FULLY_QUALIFIED, T_NAME_RELATIVE])) {
            // Over-approximate ambiguous names, including imported aliases.
            $selected += $symbols[$word] ?? [];
        } elseif ($token->id === T_CONSTANT_ENCAPSED_STRING) {
            $literal = trim($word, "'\"");
            if ($last === '(' && $previous === 'extension_loaded' && isset($available[$literal])) {
                $selected[$literal] = true;
            }
            foreach (['sqlite', 'mysql'] as $driver) {
                if (str_starts_with($literal, "$driver:") && isset($available["pdo_$driver"])) {
                    $selected["pdo_$driver"] = true;
                }
            }
            $selected += $symbols[ltrim($literal, '\\')] ?? [];
        }
        $fourth = $third;
        $third = $previous;
        $previous = $last;
        $last = $word;
    }
}
$pending = array_keys($selected);
while ($pending) {
    foreach ($dependencies[array_pop($pending)] ?? [] as $dependency) {
        if (!isset($selected[$dependency])) {
            $pending[] = $dependency;
            $selected[$dependency] = true;
        }
    }
}
unset($selected['core']);
ksort($selected);
echo json_encode([array_keys($selected), $dynamicPdo ? PDO::getAvailableDrivers() : null], JSON_THROW_ON_ERROR);

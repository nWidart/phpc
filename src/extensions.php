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

foreach ($files as $file) {
    $bytes = file_get_contents($file);
    if ($bytes === false) exit(1);
    $last = $previous = '';
    // Leave compiler diagnostics for OPcache to replay on first load.
    foreach (@PhpToken::tokenize($bytes) as $token) {
        if ($token->isIgnorable()) continue;
        $word = strtolower(ltrim($token->text, '\\'));
        if ($token->is([T_STRING, T_NAME_QUALIFIED, T_NAME_FULLY_QUALIFIED, T_NAME_RELATIVE])) {
            // Over-approximate ambiguous names, including imported aliases.
            $selected += $symbols[$word] ?? [];
        } elseif ($token->id === T_CONSTANT_ENCAPSED_STRING) {
            $literal = trim($word, "'\"");
            if ($last === '(' && $previous === 'extension_loaded' && isset($available[$literal])) {
                $selected[$literal] = true;
            }
            if (str_starts_with($literal, 'sqlite:')) $selected['pdo_sqlite'] = true;
            $selected += $symbols[ltrim($literal, '\\')] ?? [];
        }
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
echo json_encode(array_keys($selected), JSON_THROW_ON_ERROR);

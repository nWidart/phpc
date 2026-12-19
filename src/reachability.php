<?php
// Appended to discover.php for the optional report and untrained budgets. Never require project code.
function classFile(string $name, array $classMap, array $prefixes, array $files): ?string {
    if (isset($classMap[$name])) return $classMap[$name];
    // Try the most specific PSR-4 prefix first, then the fallback directories.
    $prefix = $name;
    do {
        $end = strrpos($prefix, '\\');
        $prefix = $end === false ? '' : substr($prefix, 0, $end);
        $key = $prefix === '' ? '' : $prefix . '\\';
        foreach ($prefixes[$key] ?? [] as $dir) {
            $path = $dir . str_replace('\\', '/', substr($name, strlen($key))) . '.php';
            if (isset($files[$path])) return $path;
        }
    } while ($prefix !== '');
    return null;
}

function classReferences(array $tokens): Generator {
    $namespace = '';
    $aliases = [];
    $depth = $namespaceDepth = 0;
    $names = [T_STRING, T_NAME_QUALIFIED, T_NAME_FULLY_QUALIFIED, T_NAME_RELATIVE];
    foreach ($tokens as $i => $token) {
        $next = $tokens[$i+1] ?? null;
        if ($token->is(['{', T_CURLY_OPEN, T_DOLLAR_OPEN_CURLY_BRACES])) ++$depth;
        if ($token->is('}')) --$depth;
        if ($token->is(T_NAMESPACE)) {
            $namespace = $next?->is($names) ? $next->text : '';
            $aliases = [];
            $namespaceDepth = ($tokens[$i + ($namespace === '' ? 1 : 2)]->text ?? '') === '{' ? 1 : 0;
        }
        $trait = $token->is(T_USE) && $depth > $namespaceDepth && $next?->is($names);
        if (!$trait && $token->is(T_USE) && $next?->is($names)) {
            $name = ltrim($next->text, '\\');
            $alias = ($tokens[$i+2] ?? null)?->is(T_AS)
                ? ($tokens[$i+3]->text ?? '') : basename(str_replace('\\', '/', $name));
            $aliases[strtolower($alias)] = $name;
        }
        // A named parent, interface or trait loads with the declaration.
        // References in executable code can be inside an uncalled method.
        $declaration = $trait || $token->is([T_EXTENDS, T_IMPLEMENTS]);
        if ($declaration || $token->is(T_NEW)) {
            if ($next?->is(T_CLASS)) continue;
            $j = $i + 1;
        } elseif ($token->is(T_DOUBLE_COLON)) {
            $j = $i - 1;
        } else {
            continue;
        }
        do {
            $subject = $tokens[$j] ?? null;
            if (!$subject?->is($names)) {
                if (!$subject?->is(T_STATIC)) yield $token->line => [null, false];
                break;
            }
            $name = $subject->text;
            if (in_array(strtolower($name), ['self', 'parent'], true)) break;
            $first = explode('\\', $name, 2)[0];
            $alias = $aliases[strtolower($first)] ?? null;
            if ($subject->is(T_NAME_FULLY_QUALIFIED)) {
                $name = substr($name, 1);
            } elseif ($alias !== null) {
                $name = $alias . substr($name, strlen($first));
            } else {
                if ($subject->is(T_NAME_RELATIVE)) $name = substr($name, 10);
                if ($namespace !== '') $name = "$namespace\\$name";
            }
            yield $token->line => [$name, $declaration];
            $j += 2;
        } while ($declaration && ($tokens[$j-1]->text ?? '') === ',');
    }
}

function psrPrefixes(array $root, array $records): array {
    $prefixes = [];
    foreach (array_merge([$root], $records) as $index => $package) {
        $base = $index ? 'vendor/' . $package['name'] . '/' : '';
        foreach ($package['autoload']['psr-4'] ?? [] as $prefix => $dirs) {
            foreach ((array)$dirs as $dir) {
                $path = relative($base . $dir);
                $prefixes[$prefix][] = $path === '' ? '' : "$path/";
            }
        }
    }

    return $prefixes;
}

// Each target must be an existing inventory key. Dynamic loads and paths
// outside the inventory cannot add files or open additional streams.
function moduleEdges(string $file, array $files, array $eager, array $classMap, array $prefixes): Generator {
    if ($file === 'vendor/autoload.php') {
        foreach ($eager as $path => $_) yield [$file, 'autoload.files', $path, null, true];
    }
    $tokens = array_values(array_filter(@PhpToken::tokenize(file_get_contents($file)),
        static fn($t) => !$t->isIgnorable()));
    foreach (includePaths($file, $tokens) as $at => $path) {
        if ($path === null) {
            yield [$at, 'dynamic-include', null, null, false];
            continue;
        }
        try {
            $target = relative($path);
        } catch (RuntimeException) {
            $target = null;
        }
        yield [$at, 'include', $target, null, true];
    }
    foreach ($tokens as $i => $token) {
        if ($token->is(T_EVAL)) {
            yield ["$file:$token->line", 'eval', null, null, false];
        } elseif ($token->is(T_VARIABLE) && ($tokens[$i+1]->text ?? '') === '(' &&
                  !($tokens[$i-1] ?? null)?->is(T_NEW)) {
            yield ["$file:$token->line", 'dynamic-call', null, null, false];
        }
    }
    foreach (classReferences($tokens) as $line => [$name, $declaration]) {
        if ($name === null) {
            yield ["$file:$line", 'dynamic-class', null, null, false];
        } else {
            yield ["$file:$line", 'class', classFile($name, $classMap, $prefixes, $files), $name, $declaration];
        }
    }
}

// Visit stronger paths first, including cycles. After two speculative class
// hops leave the long tail at ordinary weight. Never prune the inventory.
function modulePriorities(string $entry, array $files, array $eager, array $classMap, array $prefixes): object {
    $queues = [[$entry => true], [], []];
    $weights = [];
    foreach ([64, 16, 4] as $tier => $weight) {
        while ($queues[$tier]) {
            $file = array_key_last($queues[$tier]);
            unset($queues[$tier][$file]);
            if (isset($weights[$file])) continue;
            $weights[$file] = $weight;
            foreach (moduleEdges($file, $files, $eager, $classMap, $prefixes) as [, , $target, , $strong]) {
                $next = $strong ? $tier : $tier + 1;
                if (isset($queues[$next], $files[$target]) && !isset($weights[$target])) {
                    $queues[$next][$target] = true;
                }
            }
        }
    }
    return (object)$weights;
}

function reachability(string $entry, array $files, array $root, array $records,
                      array $eager, array $classMap): array {
    $prefixes = psrPrefixes($root, $records);
    $queue = [$entry];
    $seen = $edges = $unresolved = [];
    while ($queue) {
        $file = array_pop($queue);
        if (isset($seen[$file])) continue;
        $seen[$file] = true;
        foreach (moduleEdges($file, $files, $eager, $classMap, $prefixes) as [$at, $kind, $target, $name]) {
            $item = compact('at', 'kind');
            if ($name !== null) $item['name'] = $name;
            if ($target !== null && isset($files[$target])) {
                $edges[] = $item + ['target' => $target];
                $queue[] = $target;
            } else {
                $unresolved[] = $item;
            }
        }
    }
    return [
        'reached' => array_keys(array_intersect_key($files, $seen)),
        'bundled_only' => array_keys(array_diff_key($files, $seen)),
        'edges' => $edges,
        'unresolved' => $unresolved,
    ];
}

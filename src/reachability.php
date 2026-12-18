<?php
// Appended to discover.php only for the optional report. Never require project code.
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
    $names = [T_STRING, T_NAME_QUALIFIED, T_NAME_FULLY_QUALIFIED, T_NAME_RELATIVE];
    foreach ($tokens as $i => $token) {
        $next = $tokens[$i+1] ?? null;
        if ($token->is(T_NAMESPACE)) {
            $namespace = $next?->is($names) ? $next->text : '';
            $aliases = [];
        }
        if ($token->is(T_USE) && $next?->is($names)) {
            $name = ltrim($next->text, '\\');
            $alias = ($tokens[$i+2] ?? null)?->is(T_AS)
                ? ($tokens[$i+3]->text ?? '') : basename(str_replace('\\', '/', $name));
            $aliases[strtolower($alias)] = $name;
        }
        if ($token->is([T_NEW, T_EXTENDS, T_IMPLEMENTS])) {
            if ($next?->is(T_CLASS)) continue;
            $subject = $next;
        } elseif ($token->is(T_DOUBLE_COLON)) {
            $subject = $tokens[$i-1] ?? null;
        } else {
            continue;
        }
        if (!$subject?->is($names)) {
            if (!$subject?->is(T_STATIC)) yield $token->line => null;
            continue;
        }
        $name = $subject->text;
        if (in_array(strtolower($name), ['self', 'parent'], true)) continue;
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
        yield $token->line => $name;
    }
}

function reachability(string $entry, array $files, array $root, array $records,
                      array $eager, array $classMap): array {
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

    $queue = [$entry];
    $seen = $edges = $unresolved = [];
    while ($queue) {
        $file = array_pop($queue);
        if (isset($seen[$file])) continue;
        $seen[$file] = true;
        $edge = static function (string $at, string $kind, ?string $target, ?string $name = null)
                use (&$queue, &$edges, &$unresolved, $files) {
            $item = compact('at', 'kind');
            if ($name !== null) $item['name'] = $name;
            if ($target !== null && isset($files[$target])) {
                $edges[] = $item + ['target' => $target];
                $queue[] = $target;
            } else {
                $unresolved[] = $item;
            }
        };
        if ($file === 'vendor/autoload.php') {
            foreach ($eager as $path => $_) $edge($file, 'autoload.files', $path);
        }
        $tokens = array_values(array_filter(@PhpToken::tokenize(file_get_contents($file)),
            static fn($t) => !$t->isIgnorable()));
        foreach (includePaths($file, $tokens) as $at => $path) {
            if ($path === null) {
                $edge($at, 'dynamic-include', null);
                continue;
            }
            try {
                $target = relative($path);
            } catch (RuntimeException) {
                $target = null;
            }
            $edge($at, 'include', $target);
        }
        foreach ($tokens as $i => $token) {
            if ($token->is(T_EVAL)) {
                $edge("$file:$token->line", 'eval', null);
            } elseif ($token->is(T_VARIABLE) && ($tokens[$i+1]->text ?? '') === '(' &&
                      !($tokens[$i-1] ?? null)?->is(T_NEW)) {
                $edge("$file:$token->line", 'dynamic-call', null);
            }
        }
        foreach (classReferences($tokens) as $line => $name) {
            if ($name === null) {
                $edge("$file:$line", 'dynamic-class', null);
            } else {
                $edge("$file:$line", 'class', classFile($name, $classMap, $prefixes, $files), $name);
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

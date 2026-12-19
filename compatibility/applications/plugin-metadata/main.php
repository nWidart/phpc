<?php
// Model just the Plugin Name lookup exercised by the WordPress fixture.
function raw_name(string $file): string
{
    $header = file_get_contents($file, false, null, 0, 8192);
    $pattern = '/^[ \t\/*#@]*Plugin Name:(.*)$/mi';
    if ($header === false || !preg_match($pattern, str_replace("\r", "\n", $header), $match)) {
        return '';
    }
    return trim(preg_replace('/\s*(?:\*\/|\?>).*/', '', $match[1]));
}

[, $mode, $plugin, $phase] = $argv;
$file = __DIR__ . '/plugin/' . $plugin;
if (!preg_match('/^[a-z]+\.php$/D', $plugin) || !is_file($file) || !is_readable($file)) {
    exit(2);
}

$state = getcwd() . '/active';
if ($phase === 'render' && !is_file($state)) {
    echo "Hello\n";
    return;
}

// Active plugins also have their headers checked during bootstrap.
$name = match ($mode) {
    'raw' => raw_name($file),
    'metadata' => (require __DIR__ . '/names.php')[$plugin] ?? '',
};
if ($phase === 'activate') {
    if ($name === '') {
        fwrite(STDERR, "Plugin header missing\n");
        exit(5);
    }
    $hooks = require $file;
    $hooks['activate']($state);
    // A raw match can come from a string literal. Never print its contents.
    echo 'activated ', hash('sha256', $name), "\n";
} elseif ($phase === 'render') {
    [$active, $suffix] = explode(':', file_get_contents($state), 2);
    if ($active !== $plugin) {
        exit(6);
    }
    $hooks = require $file;
    echo $hooks['render']($suffix), "\n";
} else {
    exit(2);
}

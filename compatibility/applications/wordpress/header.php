<?php
// Isolate the source read required by WordPress get_file_data().
$file = __DIR__ . '/plugin/fixture.php';
if (!is_file($file) || !is_readable($file)) {
    exit(2);
}
$header = file_get_contents($file, false, null, 0, 8192);
if ($header === false || !str_contains($header, 'Plugin Name: Fixture greeting')) {
    exit(5);
}
echo "header found\n";

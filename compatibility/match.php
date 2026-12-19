<?php
// Keep regex matching on the same PCRE as the target PHP, under a separate timeout.
$data = stream_get_contents(STDIN);
$size = (int) $argv[2];
$pattern = substr($data, 0, $size);
$delimiter = "\x01";
if ($argv[1] === 'EXPECTF') {
    // Match run-tests.php's delimiter and quoting rules for raw %r regions.
    $delimiter = '/';
    $tokens = [
        '%0' => '\x00',
        '%e' => preg_quote(DIRECTORY_SEPARATOR, $delimiter), '%s' => '[^\r\n]+', '%S' => '[^\r\n]*',
        '%a' => '.+', '%A' => '.*', '%w' => '\s*', '%i' => '[+-]?\d+',
        '%d' => '\d+', '%x' => '[0-9a-fA-F]+', '%c' => '.',
        '%f' => '[+-]?(?:\d+|(?=\.\d))(?:\.\d+)?(?:[Ee][+-]?\d+)?',
    ];
    $parts = explode('%r', $pattern);
    foreach ($parts as $index => &$part) {
        $part = $index % 2 ? "($part)" : preg_quote($part, $delimiter);
    }
    // Stock PHP expands placeholders even inside raw regions. %% has no special meaning,
    // and any other percent sequence, such as %n or %E6, stays literal text.
    $pattern = strtr(implode('', $parts), $tokens);
}
$result = preg_match($delimiter . '\A(?:' . $pattern . ')\z' . $delimiter . 's', substr($data, $size));
if ($result === false) {
    throw new RuntimeException(preg_last_error_msg());
}
echo $result;

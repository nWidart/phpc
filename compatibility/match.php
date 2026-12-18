<?php
// Keep regex matching on the same PCRE as the target PHP, under a separate timeout.
$data = stream_get_contents(STDIN);
$size = (int) $argv[2];
$pattern = substr($data, 0, $size);
if ($argv[1] === 'EXPECTF') {
    $tokens = [
        '%0' => '\x00',
        '%%' => '%', '%e' => '/', '%s' => '[^\r\n]+', '%S' => '[^\r\n]*',
        '%a' => '.+', '%A' => '.*', '%w' => '\s*', '%i' => '[+-]?\d+',
        '%d' => '\d+', '%x' => '[a-fA-F0-9]+', '%c' => '.',
        '%f' => '[+-]?(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?',
    ];
    $parts = explode('%r', $pattern);
    foreach ($parts as $index => &$part) {
        $part = $index % 2 ? "($part)" : strtr(preg_quote($part), $tokens);
    }
    $pattern = implode('', $parts);
}
$result = preg_match("\x01\\A(?:$pattern)\\z\x01s", substr($data, $size));
if ($result === false) {
    throw new RuntimeException(preg_last_error_msg());
}
echo $result;

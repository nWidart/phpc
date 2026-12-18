--TEST--
Replacement callbacks use the previous pass and enforce limits per pattern
--EXTENSIONS--
pcre
--FILE--
<?php
declare(strict_types=1);
function scale(int $value): int {
    return $value * 10;
}
$text = preg_replace_callback_array([
    '/#(\d+)/' => fn($m) => '[' . scale((int) $m[1]) . ']',
    '/\[(\d+)\]/' => fn($m) => '<' . $m[1] . '>',
], '#3 #4 [9]', 1, $changes);
echo $text, '/', $changes, "\n";
echo implode('|', preg_split('/([,;])/', 'a,b;;c', -1, PREG_SPLIT_DELIM_CAPTURE | PREG_SPLIT_NO_EMPTY));
?>
--EXPECT--
<30> #4 [9]/2
a|,|b|;|;|c

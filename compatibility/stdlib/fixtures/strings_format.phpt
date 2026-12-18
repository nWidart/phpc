--TEST--
Longest string translations, sequential replacements and indexed formatting
--FILE--
<?php
echo strtr('abc ab a', ['a' => 'ab', 'ab' => 'X', 'abc' => 'Y']), "\n";
echo str_replace(['a', 'ab'], ['ab', 'X'], 'a ab', $count), "/$count\n";
echo sprintf('%2$04X/%1$-5.3s/%3$.2F', 'abcdef', 31, 2.5);
?>
--EXPECT--
Y X ab
X Xb/4
001F/abc  /2.50

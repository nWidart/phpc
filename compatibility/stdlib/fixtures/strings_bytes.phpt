--TEST--
Byte offsets and negative lengths survive embedded NUL and non-ASCII input
--FILE--
<?php
$bytes = "é\0xé\0y";
echo strlen($bytes), '/', strpos($bytes, "\0"), '/', strrpos($bytes, 'é'), "\n";
echo bin2hex(substr($bytes, 2, -1)), "\n";
echo bin2hex(substr_replace($bytes, "\xff", -4, 2)), "\n";
echo implode('|', explode("\0", $bytes, -1));
?>
--EXPECT--
8/2/4
0078c3a900
c3a90078ff0079
é|xé

--TEST--
Binary strings, flexible heredoc and interpolation
--FILE--
<?php
$data = ['name' => 'café'];
$text = <<<VALUE
    [{$data['name']}]
    x\x00y
    VALUE;
echo strlen($text), '/', bin2hex($text);
?>
--EXPECT--
11/5b636166c3a95d0a780079

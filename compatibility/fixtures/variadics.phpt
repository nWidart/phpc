--TEST--
First-class callable, variadic named arguments and unpacking
--FILE--
<?php
function format(string $prefix, ...$rest): string {
    $out = $prefix;
    foreach ($rest as $k => $v) {
        $out .= " [$k=$v]";
    }
    return $out;
}
$f = format(...);
echo $f(...['items', 'a', 'id' => 3], count: 2);
?>
--EXPECT--
items [0=a] [id=3] [count=2]

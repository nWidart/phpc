--TEST--
Array key conversion, union and unpacking
--FILE--
<?php
$a = ['01' => 'a', '1' => 'b', true => 'c', null => 'd'];
$b = [1 => 'ignored', '01' => 'replaced'];
foreach ([$a + $b, [...$a, ...$b]] as $map) {
    foreach ($map as $key => $val) {
        echo gettype($key), "($key)=$val ";
    }
    echo ".\n";
}
?>
--EXPECT--
string(01)=a integer(1)=c string()=d .
string(01)=replaced integer(0)=c string()=d integer(1)=ignored .

--TEST--
Magic access, null coalescing and invocation
--FILE--
<?php
$obj = new class {
    function __isset($k) { echo "?$k "; return $k === 'x'; }
    function __get($k) { echo "+$k "; return 4; }
    function __invoke(...$args) { return array_sum($args); }
};
echo $obj($obj->x ?? 2, $obj->y ?? 3);
?>
--EXPECT--
?x +x ?y 7

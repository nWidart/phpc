--TEST--
A local array owns its object until the suspended fiber returns
--FILE--
<?php
class Sentinel {
    public function __destruct() { echo "destroyed\n"; }
}
$worker = new Fiber(function () {
    $hold = [new Sentinel];
    Fiber::suspend();
    echo "resumed\n";
});
$worker->start();
echo "suspended\n";
$worker->resume();
--EXPECT--
suspended
resumed
destroyed

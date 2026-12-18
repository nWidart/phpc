--TEST--
Fiber suspension and exception injection
--FILE--
<?php
$f = new Fiber(function () {
    try {
        Fiber::suspend('paused');
    } catch (DomainException $e) {
        return $e->getMessage();
    }
});
echo $f->start(), "\n";
$f->throw(new DomainException('recovered'));
echo $f->getReturn();
?>
--EXPECT--
paused
recovered

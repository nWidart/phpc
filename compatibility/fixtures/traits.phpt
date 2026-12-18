--TEST--
Trait conflict resolution and late static binding
--FILE--
<?php
trait Left { public function label() { return static::TAG; } }
trait Right { public function label() { return 'right'; } }
class ParentNode {
    const TAG = 'parent';
    use Left, Right {
        Left::label insteadof Right;
        Right::label as alternate;
    }
}
class ChildNode extends ParentNode { const TAG = 'child'; }
$n = new ChildNode();
echo $n->label(), '/', $n->alternate();
?>
--EXPECT--
child/right

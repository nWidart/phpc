--TEST--
Switch, continue and break across nested loops
--FILE--
<?php
foreach (range(0, 3) as $i) {
    switch ($i) {
        case 0:
            continue 2;
        case 2:
            echo 'stop';
            break 2;
        default:
            echo $i;
    }
    echo '/';
}
?>
--EXPECT--
1/stop

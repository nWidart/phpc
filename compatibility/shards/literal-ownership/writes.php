<?php
if (PHP_SAPI !== 'cli') {
    header('X-Worker: ' . getmypid());
}

function exercise(int $call): array
{
    static $history = ['start'];
    $history[] = $call;
    $original = ["A\0B" => ['Hello world', 1]];
    $before = $original;
    $copy = $original;
    $alias =& $copy;
    $element =& $alias["A\0B"][0];
    $element[0] = 'J';
    $alias["A\0B"][] = $call;
    $original["A\0B"][1]++;
    $snapshot = $copy;
    $alias["A\0B"][1] = 9;
    // The snapshots now have separate arrays but still share the referenced element.
    $element .= '!';
    unset($element);

    $string = 'Hello world';
    $other = $string;
    $reference =& $string;
    $reference[0] = 'Y';
    $reference .= $call;

    return [$history, $before, $original, $copy, $snapshot, $string, $other];
}

echo json_encode([exercise(1), exercise(2)], JSON_THROW_ON_ERROR), "\n";

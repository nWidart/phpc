<?php
declare(strict_types=1);

use GuzzleHttp\Psr7\Message;

require __DIR__.'/targets.php';

function workload(string $input): string
{
    global $available;
    $limits = new RequestLimits();
    $space = [];
    foreach (explode("\n", $input) as $line) {
        $request = Message::parseRequest($line." HTTP/1.1\r\nHost: example.test\r\n\r\n");
        $target = $request->getRequestTarget();
        $space[$request->getMethod()] = $available($limits->remaining(64, $target));
    }
    return json_encode($space, JSON_THROW_ON_ERROR)."\n";
}

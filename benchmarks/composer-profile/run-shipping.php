<?php
declare(strict_types=1);

use GuzzleHttp\Psr7\Message;
use GuzzleHttp\Psr7\Response;

require __DIR__."/vendor/autoload.php";

function workload(string $wire): string
{
    $request = Message::parseRequest($wire);
    $weights = json_decode((string) $request->getBody(), true, flags: JSON_THROW_ON_ERROR);
    $cents = \Shipping\domestic($weights);
    $prices = ['domestic' => $cents];
    if ($request->getUri()->getPath() === '/compare') {
        $prices['express'] = \Shipping\express($weights);
    }
    return Message::toString(new Response(200, ['Content-Type' => 'application/json'],
        json_encode($prices, JSON_THROW_ON_ERROR)));
}

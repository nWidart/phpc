<?php
declare(strict_types=1);

use GuzzleHttp\Psr7\Message;

require __DIR__.'/psr7.php';

function workload(string $input): string
{
    $exports = [
        '/exports/orders.csv' => "id,qty\n42,3\n",
        '/exports/private/costs.csv' => "id,cost\n42,45\n",
    ];
    $request = Message::parseRequest($input);
    $private = $request->withUri($request->getUri()->withPath('/exports/private/costs.csv'));
    $status = serveExport($private, $exports)->getStatusCode();
    return $status."\n".Message::toString(serveExport($request, $exports));
}

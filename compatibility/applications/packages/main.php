<?php

declare(strict_types=1);

use App\SeatPlan;
use Brick\Math\BigInteger;
use Doctrine\Inflector\InflectorFactory;
use GuzzleHttp\Psr7\Request;

$loader = require __DIR__.'/vendor/autoload.php';
if (!$loader->isClassMapAuthoritative() || class_exists('App\\MissingHall')) {
    throw new LogicException('unexpected class map');
}

$hall = require __DIR__.'/config/hall.php';
$capacity = (new SeatPlan)->capacity($hall['rows'], $hall['width']);
try {
    $gross = BigInteger::of($argv[1])->multipliedBy($capacity);
} catch (Brick\Math\Exception\NumberFormatException $e) {
    fwrite(STDERR, get_class($e)."\n");
    exit(3);
}

$path = InflectorFactory::create()->build()->pluralize('gallery');
$request = new Request('POST', "https://example.invalid/$path", ['X-Hall' => $hall['label']], (string) $gross);
echo $request->getRequestTarget(), ' ', $request->getHeaderLine('x-hall'), ' ', $request->getBody(), "\n";

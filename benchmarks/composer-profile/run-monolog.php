<?php
declare(strict_types=1);

use Monolog\Formatter\LineFormatter;
use Monolog\Handler\StreamHandler;
use Monolog\Level;
use Monolog\Logger;
use Monolog\Processor\PsrLogMessageProcessor;

require __DIR__.'/monolog.php';

function workload(string $input): string
{
    $stream = fopen('php://memory', 'w+');
    $handler = new StreamHandler($stream, Level::Info);
    $handler->setFormatter(new LineFormatter("%level_name% %message%\n"));
    $logger = new Logger('imports', [$handler], [new PsrLogMessageProcessor()]);
    $logger->debug('Starting import');
    logImport($logger, ['file' => 'orders.csv', 'rows' => (int) $input, 'rejected' => 0, 'duplicates' => 2]);
    logImport($logger, ['file' => 'returns.csv', 'rows' => 15, 'rejected' => 3, 'duplicates' => 1]);
    rewind($stream);
    return stream_get_contents($stream);
}

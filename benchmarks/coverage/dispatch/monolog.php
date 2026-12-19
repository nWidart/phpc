<?php
declare(strict_types=1);

use Monolog\Formatter\LineFormatter;
use Monolog\Handler\StreamHandler;
use Monolog\Level;
use Monolog\Logger;
use Monolog\Processor\PsrLogMessageProcessor;

require __DIR__.'/vendor/autoload.php';

$passes = (int) ($argv[1] ?? 1);
if ($argc > 2 || $passes < 1 || ($argc === 2 && (string) $passes !== $argv[1])) {
    fwrite(STDERR, "Usage: main.php [positive-count]\n");
    exit(2);
}
$warmup = $argc === 2 ? 5 : 0;

function importedRows(array $stats): int
{
    return $stats['rows'] - $stats['rejected'] - $stats['duplicates'];
}

function logImport(Logger $logger, array $stats): void
{
    $level = $stats['rejected'] > 0 ? Level::Warning : Level::Info;
    $logger->log($level, '{file} imported={imported} rejected={rejected}', [
        'file' => $stats['file'],
        'imported' => importedRows($stats),
        'rejected' => $stats['rejected'],
    ]);
}

$stream = fopen('php://memory', 'w+');
$handler = new StreamHandler($stream, Level::Info);
$handler->setFormatter(new LineFormatter("%level_name% %message%\n"));
$logger = new Logger('imports', [$handler], [new PsrLogMessageProcessor()]);

for ($i = -$warmup; $i < $passes; ++$i) {
    if ($warmup && $i === 0) {
        $started = hrtime(true);
    }
    if (!ftruncate($stream, 0) || !rewind($stream)) {
        throw new RuntimeException('Cannot reset log stream');
    }
    $logger->debug('Starting import');
    logImport($logger, ['file' => 'orders.csv', 'rows' => 42, 'rejected' => 0, 'duplicates' => 2]);
    logImport($logger, ['file' => 'returns.csv', 'rows' => 15, 'rejected' => 3, 'duplicates' => 1]);

    rewind($stream);
    $log = stream_get_contents($stream);
    if ($log !== "INFO orders.csv imported=40 rejected=0\nWARNING returns.csv imported=11 rejected=3\n") {
        throw new RuntimeException('Unexpected import log: '.$log);
    }
}
if ($warmup) {
    fwrite(STDERR, (hrtime(true) - $started)."\n");
}
echo $log;

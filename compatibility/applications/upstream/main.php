<?php

declare(strict_types=1);

require __DIR__.'/vendor/autoload.php';

$report = getenv('PHPC_STATE_DIR').'/report.xml';
$status = (new PHPUnit\TextUI\Application)->run([
    'phpunit', '--no-configuration', '--no-output', '--do-not-cache-result',
    '--log-junit', $report, __DIR__.'/app/RepositoryTest.php',
]);
if ($status !== 0) {
    exit($status);
}

$xml = simplexml_load_file($report);
echo count($xml->xpath('//testcase')), ' tests, ', count($xml->xpath('//failure|//error|//skipped')), " unsuccessful\n";

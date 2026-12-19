<?php

declare(strict_types=1);

namespace App;

use App\Services\Pricing;
use Symfony\Component\Console\Application;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\ArrayInput;
use Symfony\Component\Console\Input\InputInterface;
use Symfony\Component\Console\Output\BufferedOutput;
use Symfony\Component\Console\Output\OutputInterface;
use Symfony\Component\DependencyInjection\ContainerBuilder;

require __DIR__.'/vendor/autoload.php';

$passes = (int) ($argv[1] ?? 1);
if ($argc > 2 || $passes < 1 || ($argc === 2 && (string) $passes !== $argv[1])) {
    fwrite(STDERR, "Usage: main.php [positive-count]\n");
    exit(2);
}
$warmup = $argc === 2 ? 5 : 0;

final class QuoteCommand extends Command
{
    public function __construct(private readonly Pricing $pricing)
    {
        parent::__construct('quote');
    }

    protected function execute(InputInterface $input, OutputInterface $output): int
    {
        $output->writeln('Subtotal: '.$this->pricing->total(1200, 3));

        return Command::SUCCESS;
    }
}

$container = new ContainerBuilder();
$container->register(Pricing::class);
$container->register(QuoteCommand::class)->setAutowired(true)->setPublic(true);
$container->compile();

$console = new Application('Quotes');
$console->addCommand($container->get(QuoteCommand::class));
$console->setDefaultCommand('quote');
$console->setAutoExit(false);

for ($i = -$warmup; $i < $passes; ++$i) {
    if ($warmup && $i === 0) {
        $started = hrtime(true);
    }
    $output = new BufferedOutput();
    $status = $console->run(new ArrayInput(['command' => 'quote']), $output);
    $line = $output->fetch();
    if ($status !== Command::SUCCESS || $line !== "Subtotal: 3600\n") {
        throw new \RuntimeException('Unexpected quote: '.$line);
    }
}
if ($warmup) {
    fwrite(STDERR, (hrtime(true) - $started)."\n");
}
echo $line;

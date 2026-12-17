<?php

declare(strict_types=1);

namespace App;

use App\Services\Pricing;
use Symfony\Component\Console\Application;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\InputInterface;
use Symfony\Component\Console\Output\OutputInterface;
use Symfony\Component\DependencyInjection\ContainerBuilder;

require __DIR__.'/vendor/autoload.php';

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
exit($console->run());

<?php

declare(strict_types=1);

use App\SeatPlan;
use Symfony\Component\Console\Application;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\InputArgument;
use Symfony\Component\Console\Input\InputInterface;
use Symfony\Component\Console\Output\ConsoleOutputInterface;
use Symfony\Component\Console\Output\OutputInterface;
use Symfony\Component\DependencyInjection\ContainerBuilder;

require __DIR__.'/vendor/autoload.php';

final class CapacityCommand extends Command
{
    public function __construct(private SeatPlan $plan, private array $hall)
    {
        parent::__construct('hall:capacity');
        $this->addArgument('reserved', InputArgument::REQUIRED);
    }

    protected function execute(InputInterface $input, OutputInterface $output): int
    {
        $reserved = $input->getArgument('reserved');
        $total = $this->plan->capacity($this->hall['rows'], $this->hall['width']);
        if (!ctype_digit($reserved) || (int) $reserved > $total) {
            $errors = $output instanceof ConsoleOutputInterface ? $output->getErrorOutput() : $output;
            $errors->writeln("Expected 0 to $total reservations");
            return Command::INVALID;
        }

        $output->writeln($this->hall['label'].' free: '.($total - (int) $reserved));
        return Command::SUCCESS;
    }
}

$builder = new ContainerBuilder();
$builder->register(SeatPlan::class);
$builder->register(CapacityCommand::class, CapacityCommand::class)->setPublic(true)->setAutowired(true)
    ->setArgument('$hall', require __DIR__.'/config/hall.php');
$builder->compile();

$console = new Application('Venue');
$console->addCommand($builder->get(CapacityCommand::class));
exit($console->run());

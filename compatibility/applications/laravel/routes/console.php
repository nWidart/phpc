<?php

use App\SeatPlan;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\Artisan;

Artisan::command('hall:capacity {label}', function (SeatPlan $plan, string $label): int {
    if (trim($label) === '') {
        $this->error('Hall label cannot be blank');
        return Command::INVALID;
    }

    $this->line($label.': '.$plan->capacity(config('hall.rows'), config('hall.width')));
    return Command::SUCCESS;
});

<?php

use App\SeatPlan;
use Illuminate\Support\Facades\Artisan;

Artisan::command('hall:capacity {label}', function (SeatPlan $plan, string $label): void {
    $this->line($label.': '.$plan->capacity(config('hall.rows'), config('hall.width')));
});

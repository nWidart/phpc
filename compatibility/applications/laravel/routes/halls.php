<?php

use App\SeatPlan;
use Illuminate\Support\Facades\Route;

Route::get('/halls/{id}', function (SeatPlan $plan, string $id) {
    $total = $plan->capacity(config('hall.rows'), config('hall.width'));
    if ($id === '0') {
        throw new DomainException('closed');
    }

    $label = config('hall.label');
    return request()->boolean('poster')
        ? view('poster', compact('id', 'label', 'total'))
        : response()->json(compact('id', 'label', 'total'));
})->whereNumber('id');

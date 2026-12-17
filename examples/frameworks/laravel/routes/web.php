<?php

declare(strict_types=1);

use App\Http\Controllers\QuoteController;
use App\Http\Middleware\QuoteCurrency;
use Illuminate\Support\Facades\Route;

Route::get('/quote', QuoteController::class)->middleware(QuoteCurrency::class);

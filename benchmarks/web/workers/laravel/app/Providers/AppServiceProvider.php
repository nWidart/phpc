<?php

namespace App\Providers;

use Illuminate\Support\ServiceProvider;

class AppServiceProvider extends ServiceProvider
{
    public function register(): void
    {
        // The worker harness counts application boots in the server log.
        error_log('phpc fixture application booted');
    }
}

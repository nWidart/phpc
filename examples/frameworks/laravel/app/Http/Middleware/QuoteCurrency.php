<?php

declare(strict_types=1);

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

final class QuoteCurrency
{
    public function handle(Request $request, Closure $next): Response
    {
        $request->attributes->set('currency', 'EUR');

        return $next($request);
    }
}

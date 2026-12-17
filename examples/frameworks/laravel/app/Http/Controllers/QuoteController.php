<?php

declare(strict_types=1);

namespace App\Http\Controllers;

use App\Services\Pricing;
use Illuminate\Contracts\View\View;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;

final class QuoteController
{
    public function __invoke(Request $request, Pricing $pricing): JsonResponse|View
    {
        $quote = [
            'currency' => $request->attributes->get('currency'),
            'total' => $this->adjust($pricing->total(1200, 3)),
        ];

        return $request->expectsJson() ? response()->json($quote) : view('quote', $quote);
    }

    public function adjust(int $amount): int
    {
        return $amount + 99;
    }
}

<?php

namespace App;

use Symfony\Component\HttpFoundation\JsonResponse;
use Symfony\Component\HttpKernel\Event\ExceptionEvent;
use Symfony\Component\HttpKernel\Exception\HttpExceptionInterface;

// Render errors as JSON. The packaged HTML error page cannot include its stylesheet.
final class JsonErrors
{
    public function __invoke(ExceptionEvent $event): void
    {
        $error = $event->getThrowable();
        $status = $error instanceof HttpExceptionInterface ? $error->getStatusCode() : 409;
        $event->setResponse(new JsonResponse(['error' => $error->getMessage()], $status));
    }
}

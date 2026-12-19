<?php

namespace App\Controller;

use App\Visits;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\JsonResponse;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;

final class HallController extends AbstractController
{
    public function __construct(private Visits $visits)
    {
    }

    // Visits implements ResetInterface, so every request starts at zero.
    public function show(Request $request, string $id): JsonResponse
    {
        return $this->json([
            'id' => $id,
            'visits' => $this->visits->add(),
            'query' => $request->query->all(),
            'cookies' => $request->cookies->all(),
            'secure' => $request->isSecure(),
            'env' => $_SERVER['APP_ENV'] ?? null,
        ]);
    }

    public function echo(Request $request): Response
    {
        $file = $request->files->get('file');
        $body = $request->getContent().'|'.json_encode($request->request->all()).'|';
        if ($file) {
            $body .= $file->getClientOriginalName().':'.$file->getSize();
        }
        return new Response($body, 202, ['X-Echo' => 'yes']);
    }

    public function session(Request $request): JsonResponse
    {
        $session = $request->getSession();
        $session->set('count', $session->get('count', 0) + 1);
        return $this->json(['count' => $session->get('count')]);
    }

    public function fail(): Response
    {
        throw new \DomainException('closed');
    }

    public function away(): Response
    {
        return $this->redirect('/halls/1');
    }
}

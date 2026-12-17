<?php
// Round-trip real encrypted cookies. Never compare or log key material,
// ciphertext, timestamps or the randomly generated session IDs themselves.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$kernel = $app->make(Kernel::class);
$cookies = [];
$last = null;
foreach (['fresh', 'resume', 'invalid', 'resume'] as $case) {
    if (isset($session)) {
        $session->flush();
    }
    if ($case === 'invalid') {
        $cookies = array_fill_keys(array_keys($cookies), 'broken');
    }
    $request = Request::create('/quote', 'GET', cookies: $cookies, server: ['HTTP_ACCEPT' => 'application/json']);
    $response = $kernel->handle($request);
    $kernel->terminate($request, $response);
    $session = $request->session();
    $id = $session->getId();
    if (!$response->isOk() || $response->getContent() !== '{"currency":"EUR","total":3699}'
        || !$session->token() || ($session->token() === ($token ?? null)) !== ($case === 'resume')
        || strlen($id) !== 40 || ($id === $last) !== ($case === 'resume')) {
        throw new RuntimeException("Unexpected response or session in $case");
    }
    $last = $id;
    $token = $session->token();
    $cookies = [];
    foreach ($response->headers->getCookies() as $cookie) {
        $name = $cookie->getName();
        $value = $cookie->getValue();
        if (!$value || $value === $id || $value === $session->token()) {
            throw new RuntimeException("Expected encrypted cookie in $case");
        }
        $cookies[$name] = $value;
        echo json_encode([$case, $name, $cookie->getPath(), $cookie->isHttpOnly(),
            $cookie->isSecure(), $cookie->getSameSite()], JSON_THROW_ON_ERROR), "\n";
    }
    if (!isset($cookies['XSRF-TOKEN'], $cookies[$session->getName()])) {
        throw new RuntimeException("Missing response cookies in $case");
    }
}

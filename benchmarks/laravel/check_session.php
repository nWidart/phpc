<?php
// Compare frozen-clock expiry and flash aging under stock and specialized Laravel.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;
use Illuminate\Foundation\Http\Middleware\PreventRequestForgery;
use Illuminate\Http\Request;
use Illuminate\Session\ArraySessionHandler;
use Illuminate\Session\Middleware\StartSession;
use Illuminate\Session\Store;
use Illuminate\Support\Carbon;
use Illuminate\Support\DateFactory;
use Illuminate\Support\InteractsWithTime;

define('LARAVEL_START', microtime(true));
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$app->instance('request', Request::create('/quote'));
$app->make(Kernel::class)->bootstrap();
$start = $app->make(StartSession::class);
$xsrf = $app->make(PreventRequestForgery::class);
$expires = (new ReflectionMethod($start, 'getCookieExpirationDate'))->getClosure($start);
$available = (new ReflectionMethod($xsrf, 'availableAt'))->getClosure($xsrf);
$other = new class {
    use InteractsWithTime;
    public function timestamp($value) { return $this->availableAt($value); }
};
class_exists(\Carbon\CarbonInterval::class);
foreach (['UTC', 'Europe/Brussels', 'America/New_York'] as $zone) {
    date_default_timezone_set($zone);
    foreach (['2024-02-29 23:59:59.999123', '2025-03-30 01:55:00', '2025-11-02 00:45:00'] as $stamp) {
        Carbon::setTestNow(Carbon::parse($stamp, $zone));
        foreach ([0, 1, 120, -5, 0.125, 525600, 525601, '30'] as $minutes) {
            $app['config']->set('session.lifetime', $minutes);
            $result = $expires();
            $seconds = $minutes * 60;
            $timestamp = $available($seconds);
            if ($timestamp !== $other->timestamp($seconds) || $result->getTimestamp() !== $timestamp) {
                throw new RuntimeException("Unexpected expiry for $zone $stamp $minutes");
            }
            echo $zone, ' ', $minutes, ' ', $result->format('U.u e'), ' ', $timestamp, "\n";
        }
    }
}
date_default_timezone_set('UTC');
Carbon::setTestNow(Carbon::parse('2030-01-01 01:02:03.456789', 'UTC'));
$app['config']->set('session.lifetime', 120);
DateFactory::useCallable(fn ($time) => $time->addDay());
echo 'factory ', $expires()->format('U.u'), "\n";
DateFactory::useDefault();
$app['config']->set('session.expire_on_close', true);
if ($expires() !== 0) {
    throw new RuntimeException('Close-only session must not have a fixed expiry');
}
echo 'interval ', $available(new DateInterval('PT30S')), ' absolute ', $available(Carbon::now()), "\n";
Carbon::setTestNow();
// Carbon's parser can fail under a very low PCRE limit. Keep its behavior
// including the resulting regex state, without recording the system clock.
$limit = ini_set('pcre.backtrack_limit', '1');
try {
    $time = $available(7200);
    $error = preg_last_error();
    echo 'limited ', (int) ($time > time() + 3600), ' ', $error, "\n";
} finally {
    ini_set('pcre.backtrack_limit', $limit);
}

foreach ([
    [], ['_flash' => ['old' => [], 'new' => []]],
    ['_flash' => ['old' => ['a'], 'new' => ['b']], 'a' => 1, 'b' => 2],
    ['_flash' => ['new' => [], 'old' => [], 'extra' => true]],
    ['_flash.old' => ['x'], '_flash.new' => ['y'], 'x' => 1, 'y' => 2],
    ['_flash' => null], ['_flash' => 'bad'],
] as $attributes) {
    $store = new Store('test', new ArraySessionHandler(1));
    (function () use ($attributes) { $this->attributes = $attributes; })->call($store);
    $store->ageFlashData();
    echo json_encode($store->all(), JSON_THROW_ON_ERROR), "\n";
}
$custom = new class('test', new ArraySessionHandler(1)) extends Store {
    public function forget($keys) { echo "custom forget\n"; parent::forget($keys); }
};
$custom->ageFlashData();

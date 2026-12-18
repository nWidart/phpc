<?php
// Compare stdout with stock. PHPC_SESSION_TRACE=1 emits exactly two staged
// "phpc_session flash" lines (absent and empty), and none on stock.
declare(strict_types=1);

use Illuminate\Session\ArraySessionHandler;
use Illuminate\Session\Store;
use Illuminate\Support\Arr;
use Illuminate\Support\Collection;

if ($argc !== 2) {
    fwrite(STDERR, "Usage: php check_flash.php APP_ROOT\n");
    exit(2);
}
require $argv[1].'/vendor/autoload.php';

// The shortcut checks both classes without autoloading, even on the first call.
if (!class_exists(Arr::class) || !class_exists(Collection::class)) {
    throw new RuntimeException('Missing Laravel collection helpers');
}

function age(string $case, Store $store, array $expected): void
{
    $store->ageFlashData();
    $actual = $store->all();
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR), "\n";
    if ($actual !== $expected) {
        throw new RuntimeException("Unexpected flash data for $case");
    }
}

$empty = ['old' => [], 'new' => []];
$store = new Store('test', new ArraySessionHandler(1));
age('absent', $store, ['_flash' => $empty]);
$store->put('cart.quantity', 2);
age('empty', $store, ['_flash' => $empty, 'cart' => ['quantity' => 2]]);

$store->flash('notice', 'expires');
age('new-only', $store, [
    '_flash' => ['old' => ['notice'], 'new' => []],
    'cart' => ['quantity' => 2],
    'notice' => 'expires',
]);
$store->flash('cart.message', 'saved');
age('promote', $store, [
    '_flash' => ['old' => ['cart.message'], 'new' => []],
    'cart' => ['quantity' => 2, 'message' => 'saved'],
]);
age('expire', $store, ['_flash' => $empty, 'cart' => ['quantity' => 2]]);

// Isolate each literal key with otherwise eligible metadata. put() would
// interpret the dots, so seed the raw attributes a session handler can load.
foreach ([
    'literal-old' => [
        ['_flash.old' => ['a'], 'a' => 1],
        ['_flash.old' => ['a'], '_flash' => $empty],
    ],
    'literal-new' => [
        ['_flash.new' => ['b'], 'b' => 2, '_flash' => $empty],
        ['_flash.new' => ['b'], 'b' => 2, '_flash' => ['old' => ['b'], 'new' => []]],
    ],
] as $case => [$attributes, $expected]) {
    $store = new Store('test', new ArraySessionHandler(1));
    (function () use ($attributes) { $this->attributes = $attributes; })->call($store);
    age($case, $store, $expected);
}

$custom = new class('test', new ArraySessionHandler(1)) extends Store {
    public array $calls = [];

    public function forget($keys)
    {
        $this->calls[] = ['forget', $keys];
        parent::forget($keys);
    }

    public function put($key, $value = null)
    {
        $this->calls[] = ['put', $key, $value];
        parent::put($key, $value);
    }
};
foreach (['custom-absent', 'custom-empty'] as $case) {
    $custom->calls = [];
    age($case, $custom, ['_flash' => $empty]);
    if ($custom->calls !== [['forget', []], ['put', '_flash.old', []], ['put', '_flash.new', []]]) {
        throw new RuntimeException("Unexpected store overrides for $case");
    }
}

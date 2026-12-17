<?php
// Differential checks against the actual installed framework. The same
// program runs with each autoloader and no changes to either project.
declare(strict_types=1);

use Illuminate\Foundation\Application;

require $argv[1].'/vendor/autoload.php';

interface Store {}
final class Db implements Store {
    public function __construct(public string $name = 'default') {}
}
final class Service {
    public function __construct(public Store $store) {}
}
final class PairOfServices {
    public function __construct(public Store $left, public Store $right) {}
}
final class OptionalService {
    public function __construct(public ?Store $store = null) {}
}
final class Fails {
    public function __construct(public Store $store) {
        throw new RuntimeException($store->name);
    }
}
final class CustomApp extends Application {
    public function make($abstract, array $parameters = []) {
        return $abstract === Store::class ? new Db('custom') : parent::make($abstract, $parameters);
    }
}

$app = new Application();
$app->instance('db', new Db('first'));
$app->alias('db', Store::class);
$first = $app->make(Service::class);
$second = $app->make(Service::class);
var_dump($first !== $second, $first->store === $second->store, $second->store->name);
$app->instance('db', new Db('second'));
var_dump($app->make(Service::class)->store->name);
var_dump($app->makeWith(Service::class, ['store' => new Db('override')])->store->name);
var_dump($app->make(OptionalService::class)->store->name);
var_dump($app->make(OptionalService::class)->store->name);
foreach ([1, 2] as $i) {
    try {
        $app->make(Fails::class);
    } catch (RuntimeException $error) {
        echo $error->getMessage(), ' ', $error->getTrace()[0]['line'], PHP_EOL;
    }
}
$other = new CustomApp();
var_dump($other->make(Service::class)->store->name);
$app->resolving(Service::class, function ($s) { echo 'resolving ', $s->store->name, PHP_EOL; });
$app->afterResolving(Service::class, function ($s) { echo 'after ', $s->store->name, PHP_EOL; });
$app->make(Service::class);
$app->when(Service::class)->needs(Store::class)->give(fn () => new Db('context'));
var_dump($app->make(Service::class)->store->name);
$app = new Application();
$app->instance(Store::class, new Db('initial'));
$app->make(PairOfServices::class);
$app->make(PairOfServices::class);
$app->beforeResolving(Store::class, function () { echo 'before', PHP_EOL; });
$app->make(PairOfServices::class);
$app->make(Store::class);
$app = new Application();
$app->bind(Store::class, fn () => new Db('transient'));
$pair = $app->make(PairOfServices::class);
var_dump($pair->left !== $pair->right);
$app->singleton(Store::class, fn () => new Db('shared'));
$pair = $app->make(PairOfServices::class);
var_dump($pair->left === $pair->right, $pair->left->name);
$app->alias('x', 'y');
$app->alias('y', 'x');
try {
    $app->make('x');
} catch (LogicException $error) {
    echo $error->getMessage(), PHP_EOL;
}

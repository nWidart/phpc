<?php
declare(strict_types=1);

use PhpParser\Node\Stmt\ClassMethod;
use PhpParser\NodeFinder;
use PhpParser\ParserFactory;

require __DIR__.'/vendor/autoload.php';

function isActionName(string $name): bool
{
    return str_ends_with($name, 'Action');
}

function compareActions(string $left, string $right): int
{
    return strcmp($left, $right);
}

function publicActions(string $source): array
{
    $parser = (new ParserFactory())->createForHostVersion();
    $tree = $parser->parse($source);
    $methods = (new NodeFinder())->findInstanceOf($tree, ClassMethod::class);
    $actions = [];
    foreach ($methods as $method) {
        $name = $method->name->toString();
        if ($method->isPublic() && isActionName($name)) {
            $actions[] = $name;
        }
    }
    usort($actions, 'compareActions');
    return $actions;
}

$actions = publicActions(<<<'PHP'
<?php
final class OrdersController
{
    public function __construct(private Orders $orders) {}

    public function showAction(int $id): Order
    {
        return $this->orders->find($id);
    }

    private function draftAction(): Order
    {
        return $this->orders->draft();
    }

    public function createAction(): Order
    {
        return $this->orders->save($this->draftAction());
    }
}
PHP);

if ($actions !== ['createAction', 'showAction']) {
    throw new RuntimeException('Unexpected public actions: '.json_encode($actions));
}
echo implode(', ', $actions), "\n";

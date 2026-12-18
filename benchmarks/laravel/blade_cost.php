<?php
// Integer-only diagnostic. Raw echoes and native foreach change general Blade semantics.
declare(strict_types=1);

use Illuminate\Contracts\Http\Kernel;

if ($argc !== 2 || !is_dir($argv[1]) || !getenv('PHPC_STATE_DIR')) {
    fwrite(STDERR, "Usage: php -n blade_cost.php APP_ROOT (with private PHPC_STATE_DIR and APP_KEY)\n");
    exit(2);
}
require $argv[1].'/vendor/autoload.php';
$app = require $argv[1].'/bootstrap/app.php';
$app->make(Kernel::class)->bootstrap();
$views = $app->make('view');
$directory = getenv('PHPC_STATE_DIR').'/diagnostic-'.bin2hex(random_bytes(6));
if (!mkdir($directory, 0700)) {
    throw new RuntimeException('Cannot create private view directory');
}

$orders = array_fill(0, 40, range(1, 10));
$expected = '';
foreach ($orders as $order => $lines) {
    $expected .= '<ul>';
    foreach ($lines as $index => $item) {
        $expected .= '<li>'.($order + 1).':'.$index.'='.$item.'</li>';
    }
    $expected .= '</ul>';
}
$blade = '@foreach($orders as $lines)<ul>@foreach($lines as $item)<li>{{ $loop->parent->iteration }}:{{ $loop->index }}={{ $item }}</li>@endforeach</ul>@endforeach';
$plain = '<?php foreach ($orders as $order => $lines): ?><ul><?php foreach ($lines as $index => $item): ?><li>{{ $order + 1 }}:{{ $index }}={{ $item }}</li><?php endforeach; ?></ul><?php endforeach; ?>';
$raw = static fn ($view) => str_replace(['{{', '}}'], ['{!!', '!!}'], $view);
$templates = ['blade' => $blade, 'raw' => $raw($blade), 'plain' => $plain, 'both' => $raw($plain)];
$paths = [];
$render = static fn ($path) => $views->file($path, ['orders' => $orders])->render();
foreach ($templates as $name => $template) {
    $path = $directory.'/'.$name.'.blade.php';
    if (file_put_contents($path, $template) !== strlen($template) || $render($path) !== $expected) {
        throw new RuntimeException("Invalid warmup for $name");
    }
    $compiled = file_get_contents($app->make('blade.compiler')->getCompiledPath($path));
    $escaped = in_array($name, ['blade', 'plain'], true);
    $loops = in_array($name, ['blade', 'raw'], true);
    if (substr_count($compiled, 'echo e(') !== ($escaped ? 3 : 0)
        || substr_count($compiled, '->addLoop(') !== ($loops ? 2 : 0)) {
        throw new RuntimeException("Unexpected generated code for $name");
    }
    $paths[$name] = $path;
}

// Each variant occupies each position equally and follows each other variant equally.
$ordersOfExecution = [[0, 1, 3, 2], [1, 2, 0, 3], [2, 3, 1, 0], [3, 0, 2, 1]];
$names = array_keys($paths);
$load = sys_getloadavg();
$samples = [];
for ($round = 0; $round < 40; ++$round) {
    foreach ($ordersOfExecution[$round % 4] as $position) {
        $name = $names[$position];
        $path = $paths[$name];
        for ($i = 0; $i < 25; ++$i) {
            $start = hrtime(true);
            $html = $render($path);
            $samples[$name][$round][] = hrtime(true) - $start;
            if ($html !== $expected) {
                throw new RuntimeException("Incorrect output for $name");
            }
        }
    }
}
function median(array $values): float
{
    sort($values, SORT_NUMERIC);
    $middle = intdiv(count($values), 2);
    return ($values[$middle] + $values[$middle - (count($values) % 2 === 0 ? 1 : 0)]) / 2;
}

$summary = [];
foreach ($samples as $name => $rounds) {
    $all = array_merge(...$rounds);
    sort($all, SORT_NUMERIC);
    $delta = array_map(static fn ($ref, $test) => median($ref) - median($test), $samples['blade'], $rounds);
    $summary[$name] = [
        'p50_ns' => median($all), 'p95_ns' => $all[(int) ceil(0.95 * count($all)) - 1],
        'max_ns' => max($all), 'paired_saving_ns' => median($delta),
        'wins' => count(array_filter($delta, static fn ($ns) => $ns > 0)),
    ];
}
echo json_encode(['php' => PHP_VERSION, 'load' => [$load, sys_getloadavg()], 'summary' => $summary,
    'samples_ns' => $samples], JSON_THROW_ON_ERROR), "\n";

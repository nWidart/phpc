<?php

declare(strict_types=1);

// Usage: main.php MODE [CUSTOMER [SEATS]]
// MODE is quote, probe, or one of the single-purpose probes at the end.
require __DIR__ . '/vendor/autoload.php';

use Acme\Invoice\Invoice;
use App\Pricing;

[, $mode, $customer, $seats] = $argv + [1 => 'quote', 2 => 'Ada', 3 => '3'];

if (class_exists(Acme\Money\Money::class, false) || !function_exists('Acme\Money\currencies')) {
    throw new LogicException('Expected an eager Composer file and lazy classes');
}

$config = include __DIR__ . '/config/app.php';
$labels = $config['labels'];
$pricing = new Pricing();

$invoice = new Invoice($config['currency']);
$invoice->addSeats($pricing->subtotal(1250, (int) $seats))
    ->addBooking(call_user_func([$pricing, 'subtotal'], 199, 2));
// eval compiles new PHP at run time. Zend runs it inside the packaged runtime.
$invoice->addDonation(eval('return 7 * 6;'));

$render = static function (string $template, array $variables): string {
    extract($variables);
    ob_start();
    include __DIR__ . "/templates/{$template}.phtml";
    return ob_get_clean();
};

switch ($mode) {
    case 'quote':
        echo $render($config['template'], [
            'customer' => $customer,
            'labels' => $labels,
            'lines' => $invoice->lines(),
            'total' => $invoice->total(),
            'style' => $config['style'],
        ]);
        echo (new Acme\Money\Money(123456, 'JPY'))->format('plain'), "\n";
        try {
            $pricing->subtotal(PHP_INT_MAX, 2);
        } catch (TypeError $error) {
            printf("%s at %s:%d\n", $error->getMessage(), basename($error->getFile()), $error->getLine());
        }
        try {
            $invoice->remove();
        } catch (BadMethodCallException $error) {
            fwrite(STDERR, $error->getMessage() . "\n");
            exit(3);
        }
        break;
    case 'probe':
        // File inventory as seen by PHP: every included file, and whether its
        // source bytes are readable. A source-free build must refuse every read.
        $render($config['template'], [
            'customer' => $customer,
            'labels' => $labels,
            'lines' => $invoice->lines(),
            'total' => $invoice->total(),
            'style' => 'plain',
        ]);
        $root = __DIR__ . '/';
        $files = [];
        foreach (get_included_files() as $file) {
            if (!str_starts_with($file, $root)) {
                throw new LogicException("Included file outside the application: {$file}");
            }
            $files[substr($file, strlen($root))] = @file_get_contents($file) !== false;
        }
        ksort($files);
        echo json_encode($files, JSON_UNESCAPED_SLASHES), "\n";
        break;
    // Stock PHP passes each probe below. A source-free build must refuse the
    // source reads. The data file and computed include are discovery gaps.
    case 'reflect-source':
        $method = new ReflectionMethod(Pricing::class, 'subtotal');
        $lines = file($method->getFileName());
        echo count($lines) > 0 ? "read {$method->getStartLine()}\n" : "empty\n";
        break;
    case 'config-data':
        echo parse_ini_string(file_get_contents(__DIR__ . '/config/labels.ini'), true)['receipt']['title'], "\n";
        break;
    case 'dynamic-include':
        $part = 'footer';
        echo include __DIR__ . "/partials/{$part}.php", "\n";
        break;
    case 'tokenize':
        echo count(token_get_all(file_get_contents(__DIR__ . '/src/Pricing.php'))) > 0 ? "tokens\n" : "none\n";
        break;
    default:
        fwrite(STDERR, "Unknown mode {$mode}\n");
        exit(2);
}

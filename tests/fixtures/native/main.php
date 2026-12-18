<?php
declare(strict_types=1);

class Invoice {
    public int $unit = 7;

    public function charge(int $quantity): int {
        $total = 0;
        for ($i = 0; $i < $quantity; ++$i) {
            $total += $this->rate();
        }
        return $total;
    }

    public function rate(): int {
        return $this->unit;
    }
}

class Discount extends Invoice {
    public function rate(): int {
        echo "discount\n";
        return 2;
    }
}

function payable(int $quantity): int {
    return \Pricing\fee($quantity) * 2;
}

function tiny(int $n): int {
    return $n + 1;
}

function cold(int $n): int {
    if ($n < 0) { return 0; }
    return $n + 7;
}

function reportFailure(Throwable $error): void {
    echo get_class($error), ' ', $error->getMessage(), "\n";
    echo basename($error->getFile()), ':', $error->getLine(), "\n";
    foreach ($error->getTrace() as $frame) {
        echo basename($frame['file']), ':', $frame['line'], ' ',
            $frame['class'] ?? '', $frame['type'] ?? '', $frame['function'], "\n";
    }
}

$invoice = new Invoice();
switch ($argv[1]) {
    case 'train':
        var_dump($invoice->charge(3), tiny(2));
        try { payable(3); } catch (Error $e) { reportFailure($e); }
        break;

    case 'property':
        var_dump($invoice->charge(3));
        $invoice->unit = 11;
        var_dump($invoice->charge(3), (new Discount())->charge(3));
        unset($invoice->unit);
        try { $invoice->charge(2); } catch (Error $e) { reportFailure($e); }
        $invoice->unit = PHP_INT_MAX;
        try { $invoice->charge(2); } catch (TypeError $e) { reportFailure($e); }
        $invoice->unit = 4;
        var_dump($invoice->charge(2));
        break;

    case 'linked':
        try { payable(3); } catch (Error $e) { reportFailure($e); }
        require __DIR__ . '/pricing.php';
        var_dump(payable(3));
        try { payable(PHP_INT_MAX); } catch (TypeError $e) { reportFailure($e); }
        var_dump(payable(4));
        break;

    case 'cold':
        var_dump(tiny(4), cold(5));
        try { cold(PHP_INT_MAX); } catch (TypeError $e) { reportFailure($e); }
        break;

    default:
        exit(1);
}
fwrite(STDERR, "done\n");
exit($argv[1] === 'cold' ? 23 : 0);

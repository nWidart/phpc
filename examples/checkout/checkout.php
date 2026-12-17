<?php
declare(strict_types=1);

function lineTotal(int $unitCents, int $quantity): int
{
    $total = $unitCents * $quantity;
    if ($quantity >= 10) {
        $bulkPercent = 10;
    } else {
        $bulkPercent = 0;
    }
    $discount = $total * $bulkPercent;
    return $total - intdiv($discount, 100);
}

function checkout(array $items, int $discountPercent): int
{
    $subtotal = 0;
    foreach ($items as $item) {
        $subtotal += lineTotal($item->unit_cents, $item->quantity);
    }
    $discount = $subtotal * $discountPercent;
    $subtotal -= intdiv($discount, 100);
    if ($subtotal < 5000) {
        $subtotal += 599;
    }
    return $subtotal;
}

function priceOrder(string $json): int
{
    $order = json_decode($json, false, 16, JSON_THROW_ON_ERROR);
    if (!is_array($order->items ?? null) || count($order->items) < 1 || count($order->items) > 1000) {
        throw new InvalidArgumentException('items must be an array of 1 to 1000 lines');
    }
    $discount = property_exists($order, 'discount_percent') ? $order->discount_percent : 0;
    if (!is_int($discount) || $discount < 0 || $discount > 50) {
        throw new InvalidArgumentException('discount_percent must be an integer from 0 to 50');
    }

    foreach ($order->items as $index => $line) {
        $unit = $line->unit_cents ?? null;
        $quantity = $line->quantity ?? null;
        if (!is_int($unit) || $unit < 1 || $unit > 1000000) {
            throw new InvalidArgumentException("items[$index].unit_cents must be an integer from 1 to 1000000");
        }
        if (!is_int($quantity) || $quantity < 1 || $quantity > 1000) {
            throw new InvalidArgumentException("items[$index].quantity must be an integer from 1 to 1000");
        }
    }

    return checkout($order->items, $discount);
}

function orderResponse(string $json): string
{
    return json_encode(['total_cents' => priceOrder($json)], JSON_THROW_ON_ERROR) . "\n";
}

const MAX_RECORD_BYTES = 1048576;
const OUTPUT_BLOCK_BYTES = 65536;

function writeOutput(string $bytes): bool
{
    while ($bytes !== '') {
        // PHP may send its warning back to the same broken stdout.
        // Report the failure on stderr and retain our exit status instead.
        $written = @fwrite(STDOUT, $bytes);
        if ($written === false || $written === 0) {
            fwrite(STDERR, "Cannot write checkout result\n");
            return false;
        }
        if ($written === strlen($bytes)) {
            return true;
        }
        $bytes = substr($bytes, $written);
    }
    return true;
}

function runBatch(bool $buffered): int
{
    // Read ahead on files and busy pipes. fgets still returns at each LF.
    stream_set_chunk_size(STDIN, 65536);
    $line = 0;
    $status = 0;
    $pending = '';
    // fgets reads at most length - 1 bytes. Allow a full record plus CRLF.
    while (($record = fgets(STDIN, MAX_RECORD_BYTES + 3)) !== false) {
        ++$line;
        $endsLine = str_ends_with($record, "\n");
        $endingBytes = $endsLine ? (str_ends_with($record, "\r\n") ? 2 : 1) : 0;
        try {
            if (strlen($record) - $endingBytes > MAX_RECORD_BYTES) {
                // Consume only the rest of this physical line, in bounded chunks.
                while (!$endsLine && ($chunk = fgets(STDIN, 8193)) !== false) {
                    $endsLine = str_ends_with($chunk, "\n");
                }
                throw new InvalidArgumentException('record exceeds ' . MAX_RECORD_BYTES . ' bytes');
            }
            $output = orderResponse($record);
        } catch (JsonException | InvalidArgumentException $error) {
            $output = json_encode(['line' => $line, 'error' => $error->getMessage()], JSON_THROW_ON_ERROR) . "\n";
            $status = 1;
        }
        if ($buffered) {
            $pending .= $output;
            if (strlen($pending) < OUTPUT_BLOCK_BYTES) {
                continue;
            }
            $output = $pending;
            $pending = '';
        }
        if (!writeOutput($output)) {
            return 2;
        }
    }
    if (!writeOutput($pending)) {
        return 2;
    }
    if (!feof(STDIN)) {
        fwrite(STDERR, "Cannot read orders\n");
        return 2;
    }
    return $status;
}

if ($argc === 2 && $argv[1] === '--batch') {
    exit(runBatch(false));
}
if ($argc === 3 && $argv[1] === '--batch' && $argv[2] === '--buffered') {
    exit(runBatch(true));
}
if ($argc !== 1) {
    fwrite(STDERR, "Usage: checkout [--batch [--buffered]]\n");
    exit(2);
}

try {
    if (!writeOutput(orderResponse(stream_get_contents(STDIN)))) {
        exit(2);
    }
} catch (JsonException | InvalidArgumentException $error) {
    fwrite(STDERR, 'Invalid order: ' . $error->getMessage() . "\n");
    exit(1);
}

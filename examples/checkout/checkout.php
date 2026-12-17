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
        $subtotal += lineTotal($item['unit_cents'], $item['quantity']);
    }
    $discount = $subtotal * $discountPercent;
    $subtotal -= intdiv($discount, 100);
    if ($subtotal < 5000) {
        $subtotal += 599;
    }
    return $subtotal;
}

try {
    $order = json_decode(stream_get_contents(STDIN), false, 16, JSON_THROW_ON_ERROR);
    if (!is_array($order->items ?? null) || count($order->items) < 1 || count($order->items) > 1000) {
        throw new InvalidArgumentException('items must be an array of 1 to 1000 lines');
    }
    $discount = property_exists($order, 'discount_percent') ? $order->discount_percent : 0;
    if (!is_int($discount) || $discount < 0 || $discount > 50) {
        throw new InvalidArgumentException('discount_percent must be an integer from 0 to 50');
    }

    $items = [];
    foreach ($order->items as $index => $line) {
        $unit = $line->unit_cents ?? null;
        $quantity = $line->quantity ?? null;
        if (!is_int($unit) || $unit < 1 || $unit > 1000000) {
            throw new InvalidArgumentException("items[$index].unit_cents must be an integer from 1 to 1000000");
        }
        if (!is_int($quantity) || $quantity < 1 || $quantity > 1000) {
            throw new InvalidArgumentException("items[$index].quantity must be an integer from 1 to 1000");
        }
        $items[] = ['unit_cents' => $unit, 'quantity' => $quantity];
    }

    $total = checkout($items, $discount);
    echo json_encode(['total_cents' => $total], JSON_THROW_ON_ERROR), "\n";
} catch (JsonException | InvalidArgumentException $error) {
    fwrite(STDERR, 'Invalid order: ' . $error->getMessage() . "\n");
    exit(1);
}

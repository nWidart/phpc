--TEST--
Typed JSON rows reject malformed and non-integer records between good records
--EXTENSIONS--
json
--FILE--
<?php
declare(strict_types=1);

function subtotal(array $rows): int {
    $sum = 0;
    foreach ($rows as $row) {
        $sum += $row->price * $row->count;
    }
    return $sum;
}

function readTotal(string $record): int {
    $data = json_decode($record, false, 8, JSON_THROW_ON_ERROR);
    if (!is_array($data->rows ?? null) || count($data->rows) < 1 || count($data->rows) > 10) {
        throw new InvalidArgumentException('rows');
    }
    foreach ($data->rows as $row) {
        $price = $row->price ?? null;
        $count = $row->count ?? null;
        if (!is_int($price) || $price < 1 || $price > 999) {
            throw new InvalidArgumentException('price');
        }
        if (!is_int($count) || $count < 1 || $count > 9) {
            throw new InvalidArgumentException('count');
        }
    }
    return subtotal($data->rows);
}

while (($record = fgets(STDIN)) !== false) {
    try {
        echo json_encode(['sum' => readTotal($record)], JSON_THROW_ON_ERROR), "\n";
    } catch (JsonException | InvalidArgumentException $e) {
        echo $e::class, '/', $e->getMessage(), "\n";
    }
}
?>
--STDIN--
{"rows":[{"price":4,"count":3},{"price":8,"count":1}]}
{"rows":[]}
{"rows":[{"price":1.0,"count":3}]}
{"rows":[{"price":3,"count":0}]}
{"rows":[
{"rows":[{"price":9,"pr\u0069ce":5,"count":3}]}
--EXPECT--
{"sum":20}
InvalidArgumentException/rows
InvalidArgumentException/price
InvalidArgumentException/count
JsonException/Syntax error
{"sum":15}

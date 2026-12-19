<?php
declare(strict_types=1);

namespace Example;

final class Receipt {
    public function total(): int {
        $db = new \SQLite3(':memory:');
        return $db->querySingle('SELECT 6 * 7');
    }
}

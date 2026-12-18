<?php
declare(strict_types=1);

function add(int $x, int $y): int { return $x + $y; }

$pdo = new PDO('sqlite::memory:');
$pdo->exec('CREATE TABLE items (price INTEGER)');
$pdo->prepare('INSERT INTO items VALUES (?)')->execute([40]);
$sqlite = new SQLite3(':memory:');
$total = add($pdo->query('SELECT price FROM items')->fetchColumn(), $sqlite->querySingle('SELECT 2'));
echo $total, ' ', mb_strtoupper('café', 'UTF-8'), ' ';
$key = str_repeat('k', 32);
$iv = str_repeat('i', 16);
$ciphertext = openssl_encrypt('ok', 'aes-256-cbc', $key, OPENSSL_RAW_DATA, $iv);
echo openssl_decrypt($ciphertext, 'aes-256-cbc', $key, OPENSSL_RAW_DATA, $iv), ' ';
$file = tempnam(sys_get_temp_dir(), 'curl');
try {
    file_put_contents($file, 'offline');
    $curl = curl_init('file://' . str_replace(' ', '%20', $file));
    curl_setopt($curl, CURLOPT_RETURNTRANSFER, true);
    echo curl_exec($curl), ' ';
} finally {
    unlink($file);
}
echo Normalizer::normalize("e\u{301}"), ' ', (new NumberFormatter('en_US', NumberFormatter::DECIMAL))->format(12345), "\n";

<?php

declare(strict_types=1);

use Doctrine\DBAL\DriverManager;
use Doctrine\DBAL\Exception\UniqueConstraintViolationException;
use Doctrine\DBAL\ParameterType;

if (!extension_loaded('pdo') || !extension_loaded('pdo_sqlite')
    || !in_array('sqlite', PDO::getAvailableDrivers(), true)) {
    fwrite(STDERR, "Missing PDO SQLite driver (ext-pdo and ext-pdo_sqlite required)\n");
    exit(2);
}

if (!isset($argv[1]) || !str_starts_with($argv[1], '/')) {
    fwrite(STDERR, "Expected an absolute SQLite path\n");
    exit(2);
}

require __DIR__ . '/vendor/autoload.php';

$db = DriverManager::getConnection(['driver' => 'pdo_sqlite', 'path' => $argv[1]]);
$db->executeStatement('CREATE TABLE seats (seat INTEGER NOT NULL UNIQUE, guest TEXT, tickets INTEGER NOT NULL)');

$db->beginTransaction();
$insert = $db->prepare('INSERT INTO seats (seat, guest, tickets) VALUES (?, ?, ?)');
foreach ([[30, "O'Neil", 2], [10, null, 1]] as [$seat, $guest, $tickets]) {
    $insert->bindValue(1, $seat, ParameterType::INTEGER);
    $insert->bindValue(2, $guest, $guest === null ? ParameterType::NULL : ParameterType::STRING);
    $insert->bindValue(3, $tickets, ParameterType::INTEGER);
    $insert->executeStatement();
}
$db->commit();

$db->beginTransaction();
$db->executeStatement('UPDATE seats SET tickets = tickets + ? WHERE seat = ?', [5, 10]);
echo 'pending ', $db->fetchOne('SELECT tickets FROM seats WHERE seat = ?', [10]), "\n";
try {
    $db->insert('seats', ['seat' => 30, 'tickets' => 1]);
    throw new RuntimeException('Duplicate seat accepted');
} catch (UniqueConstraintViolationException $error) {
    $db->rollBack();
    echo $error::class, ' ', $error->getSQLState(), "\n";
}

$db->beginTransaction();
$db->insert('seats', ['seat' => 20, 'guest' => 'Mia', 'tickets' => 3]);
$db->commit();

$select = $db->prepare('SELECT seat, guest, tickets FROM seats WHERE tickets >= ? ORDER BY seat');
$select->bindValue(1, 1, ParameterType::INTEGER);
echo json_encode($select->executeQuery()->fetchAllNumeric(), JSON_THROW_ON_ERROR), "\n";

if (($argv[2] ?? null) === '--probe') {
    $files = get_included_files();
    foreach ($files as $file) {
        if (!str_starts_with($file, '/__phpc__/') || !is_file($file) || @file_get_contents($file) !== false) {
            throw new RuntimeException("Expected a compiled module without readable source: $file");
        }
    }
    echo json_encode($files, JSON_THROW_ON_ERROR), "\n";
}

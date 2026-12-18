--TEST--
A failed unique insert rolls back and the prepared statement remains reusable
--EXTENSIONS--
pdo_sqlite
--FILE--
<?php
$db = new PDO('sqlite::memory:', null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
$db->exec('CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT UNIQUE)');
$add = $db->prepare('INSERT INTO items (label) VALUES (?)');
$db->beginTransaction();
try {
    $add->execute(['café']);
    $add->execute(['café']);
} catch (PDOException $error) {
    echo $error->getCode(), "\n";
    $db->rollBack();
}
$add->execute(['again']);
echo json_encode($db->query('SELECT * FROM items')->fetchAll(PDO::FETCH_ASSOC)), "\n";
--EXPECT--
23000
[{"id":1,"label":"again"}]

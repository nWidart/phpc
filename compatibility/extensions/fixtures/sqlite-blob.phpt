--TEST--
SQLite3 binds a blob including a NUL and non-UTF8 byte and preserves SQL NULL
--EXTENSIONS--
sqlite3
--FILE--
<?php
$db = new SQLite3(':memory:');
$stmt = $db->prepare('SELECT typeof(:b), length(:b), :b, NULL');
$stmt->bindValue(':b', "A\x00\xff", SQLITE3_BLOB);
[$type, $size, $bytes, $missing] = $stmt->execute()->fetchArray(SQLITE3_NUM);
echo $type, ' ', $size, ' ', bin2hex($bytes), "\n";
var_dump($missing);
--EXPECT--
blob 3 4100ff
NULL

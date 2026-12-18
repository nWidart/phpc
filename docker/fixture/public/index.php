<?php
// phpc-docker-source-canary
require __DIR__.'/../vendor/autoload.php';

$curl = curl_init('file:///etc/hosts');
curl_setopt($curl, CURLOPT_RETURNTRANSFER, true);
if (!curl_exec($curl)) {
    exit('curl failed');
}
$db = new PDO('sqlite:'.getenv('PHPC_STATE_DIR').'/app.sqlite');
$db->exec('CREATE TABLE IF NOT EXISTS visits (path TEXT)');
$db->prepare('INSERT INTO visits VALUES (?)')->execute([$_SERVER['REQUEST_URI']]);
echo $_SERVER['REQUEST_URI'], ' ', $db->query('SELECT COUNT(*) FROM visits')->fetchColumn();

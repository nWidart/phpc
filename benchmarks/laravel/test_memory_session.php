<?php
declare(strict_types=1);

require __DIR__.'/memory_owner.php';
require __DIR__.'/memory_session.php';

function check(bool $ok): void {
    if (!$ok) {
        throw new RuntimeException('Session invariant failed');
    }
}

function rejects(Closure $operation): void {
    try {
        $operation();
    } catch (RuntimeException) {
        return;
    }
    throw new RuntimeException('Expected session failure');
}

if ($argc === 2 && $argv[1] === '--owner') {
    MemoryOwner::serve(getenv('PHPC_SESSION_DIR'));
    exit;
}

$dir = sys_get_temp_dir().'/phpc-store-'.bin2hex(random_bytes(16));
check(mkdir($dir, 0700));
$key = bin2hex(random_bytes(16));
putenv('APP_KEY='.$key);
$owner = proc_open([PHP_BINARY, '-n', __FILE__, '--owner'],
    [['pipe', 'r'], ['pipe', 'w'], STDERR], $pipes, null, ['APP_KEY' => $key, 'PHPC_SESSION_DIR' => $dir]);
try {
    stream_set_timeout($pipes[1], 5);
    check(fgets($pipes[1]) === "ready\n");
    putenv('APP_KEY=different');
    rejects(fn () => MemoryOwner::attach($dir));
    putenv('APP_KEY='.$key);
    $memory = MemoryOwner::attach($dir);
    $store = new MemorySession($memory, $dir, 60);
    $peer = new MemorySession($memory, $dir, 60);
    $ids = [];
    for ($i = 0; count($ids) < 81; ++$i) {
        $id = sprintf('%040d', $i);
        if (crc32($id) % 64 === 0) {
            $ids[] = $id;
        }
    }

    // A worker holding stripe zero must exclude a second descriptor until
    // save/close. An unrelated stripe can still make progress.
    $probe = fopen($dir.'/lock-0', 'r+');
    check($store->read($ids[0]) === '');
    check(!flock($probe, LOCK_EX | LOCK_NB, $blocked) && $blocked);
    $independent = str_repeat('c', 40);
    check(crc32($independent) % 64 !== 0);
    check($peer->read($independent) === '');
    $peer->write($independent, 'independent');
    $peer->finish();
    $store->close();
    check(flock($probe, LOCK_EX | LOCK_NB));
    fclose($probe);
    $payload = str_repeat('p', 721);
    foreach (array_slice($ids, 0, 80) as $id) {
        check($store->read($id) === '');
        $store->write($id, $payload);
        $store->finish();
    }
    rejects(fn () => $peer->read($ids[80]));
    $peer->close();
    check($store->read($ids[0]) === $payload);
    rejects(fn () => $store->write($ids[0], $payload.'x'));
    $store->close();
    check($peer->read($ids[0]) === $payload);
    $peer->destroy($ids[0]);
    $peer->write($ids[80], 'rotated');
    $peer->finish();
    check($store->read($ids[80]) === 'rotated');
    $store->close();

    // Force one expiry in the full stripe. No sleeps or time changes.
    $offset = 4096 + intdiv(crc32($ids[0]), 64) % 80 * 768;
    check(shmop_read($memory, $offset + 1, 40) === $ids[80]);
    shmop_write($memory, pack('N', 1), $offset + 41);
    check($store->read($ids[80]) === '');
    $store->write($ids[80], 'renewed');
    $store->finish();
    check($peer->read($ids[80]) === 'renewed');
    $peer->close();
    shmop_write($memory, "\3", $offset);
    rejects(fn () => $store->read($ids[80]));
    $store->close();
} finally {
    fclose($pipes[0]);
    fclose($pipes[1]);
    check(proc_close($owner) === 0);
    check(scandir($dir) === ['.', '..']);
    rmdir($dir);
}
rejects(fn () => $store->read(str_repeat('b', 40)));
$store->close();
echo "Memory session bounds, expiry, interrupted writes and owner cleanup passed\n";

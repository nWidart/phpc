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
    // A correctly signed v1 descriptor lacks the paged store domain.
    $descriptor = file_get_contents($dir.'/owner');
    $prefix = substr($descriptor, 0, 36);
    check(file_put_contents($dir.'/owner', $prefix.hash_hmac('sha256', $prefix, $key, true)) === 68);
    rejects(fn () => MemoryOwner::attach($dir));
    check(file_put_contents($dir.'/owner', $descriptor) === 68);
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

    // Only the request lock stays held during the action. Race two
    // first reads with overlapping storage and distinct locks.
    $lock = crc32($ids[0]) % 512;
    $probe = fopen($dir.'/lock-'.$lock, 'r+');
    check($store->read($ids[0]) === '');
    check(!flock($probe, LOCK_EX | LOCK_NB, $blocked) && $blocked);
    for (;; ++$i) {
        $collision = sprintf('%040d', $i);
        if (crc32($collision) % 5120 === (crc32($ids[0]) + 5120 - 64) % 5120) {
            break;
        }
    }
    check($peer->read($collision) === '');
    $large = random_bytes(722);
    $peer->write($collision, $large);
    $peer->finish();
    $store->write($ids[0], 'late');
    $store->finish();
    check($peer->read($collision) === $large);
    $peer->destroy($collision);
    check($store->read($ids[0]) === 'late');
    $store->destroy($ids[0]);
    $independent = str_repeat('c', 40);
    check(crc32($independent) % 64 !== 0);
    check($peer->read($independent) === '');
    $peer->write($independent, 'independent');
    $peer->finish();
    $store->close();
    check(flock($probe, LOCK_EX | LOCK_NB));
    fclose($probe);
    // Exercise wrap-around, growth, shrink, binary payloads, and failed
    // growth without changing the last committed value.
    $last = 'independent';
    foreach ([0, 1, 721, 722, 1442, 1443, 8192, MemorySession::MAX_BYTES, 723, 1] as $size) {
        check($store->read($independent) === $last);
        $last = $size ? random_bytes($size) : '';
        $store->write($independent, $last);
        $store->finish();
        check($peer->read($independent) === $last);
        rejects(fn () => $peer->write($independent, str_repeat('x', MemorySession::MAX_BYTES + 1)));
        $peer->close();
    }
    // The chosen ID starts in slot 78. A third page wraps around to
    // slot zero. Corrupt just its sequence marker, then expire all pages.
    check(intdiv(crc32($independent), 64) % 80 === 78);
    $stripe = 4096 + crc32($independent) % 64 * 80 * 768;
    check($store->read($independent) === $last);
    $store->write($independent, random_bytes(1443));
    $store->finish();
    check(shmop_read($memory, $stripe, 1) === "\5");
    shmop_write($memory, "\4", $stripe);
    rejects(fn () => $peer->read($independent));
    $peer->close();
    shmop_write($memory, "\5", $stripe);
    foreach ([78, 79, 0] as $page) {
        shmop_write($memory, pack('N', 1), $stripe + $page * 768 + 41);
    }
    check($store->read($independent) === '');
    $store->write($independent, $last);
    $store->finish();
    rejects(fn () => $peer->write($independent, 'unexpected rotation target'));
    $peer->close();
    check($store->read($independent) === $last);
    $store->close();
    // A dirty stripe fails closed even when its page headers look valid.
    $dirty = 64 + crc32($independent) % 64;
    shmop_write($memory, "\1", $dirty);
    rejects(fn () => $peer->read($independent));
    $peer->close();
    check($store->read($ids[0]) === '');
    $store->close();
    shmop_write($memory, "\0", $dirty);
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
    // Fill a fragmented stripe with twenty-page records. A failed
    // expansion must leave every live page untouched. Deleting a neighbor
    // makes room for growth, and shrinking must release every surplus page.
    foreach (array_slice($ids, 1, 79) as $id) {
        check($peer->read($id) === $payload);
        $peer->destroy($id);
    }
    check($peer->read($ids[80]) === 'renewed');
    $peer->destroy($ids[80]);
    $records = [];
    foreach (array_slice($ids, 0, 4) as $id) {
        $records[$id] = random_bytes(20 * 721);
        check($store->read($id) === '');
        $store->write($id, $records[$id]);
        $store->finish();
    }
    check($store->read($ids[0]) === $records[$ids[0]]);
    rejects(fn () => $store->write($ids[0], random_bytes(MemorySession::MAX_BYTES)));
    $store->close();
    foreach ($records as $id => $value) {
        check($peer->read($id) === $value);
        $peer->close();
    }
    $peer->read($ids[1]);
    $peer->destroy($ids[1]);
    foreach ([MemorySession::MAX_BYTES, 1] as $size) {
        check($store->read($ids[0]) === $records[$ids[0]]);
        $records[$ids[0]] = random_bytes($size);
        $store->write($ids[0], $records[$ids[0]]);
        $store->finish();
    }
    $peer->read($ids[1]);
    $peer->write($ids[1], random_bytes(MemorySession::MAX_BYTES));
    $peer->finish();
    check($store->read($ids[0]) === $records[$ids[0]]);
    $store->close();
    shmop_write($memory, "\3", $offset);
    rejects(fn () => $store->read($ids[0]));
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

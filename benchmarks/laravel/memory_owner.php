<?php
// Test-only SysV session store. auth.php validates the private root before entry.
declare(strict_types=1);

final class MemoryOwner {
    public const SHARDS = 64;
    public const LOCKS = 512;
    private const SIZE = 4096 + self::SHARDS * 80 * 768;

    private static function signature(string $descriptor): string {
        $key = getenv('APP_KEY');
        if (!$key) {
            throw new RuntimeException();
        }
        return hash_hmac('sha256', 'paged-v2'.$descriptor, $key, true);
    }

    private static function create(string $path, array &$owned) {
        $file = @fopen($path, 'x+b');
        if (!$file) {
            throw new RuntimeException();
        }
        // Keep the inode pinned so cleanup can identify replaced files.
        $owned[$path] = $file;
        return $file;
    }

    public static function serve(string $dir): void {
        if (@scandir($dir) !== ['.', '..']) {
            throw new RuntimeException();
        }
        $owned = [];
        $segment = null;
        $mask = umask(0077); // Create the descriptor and shard locks as 0600.
        try {
            $owner = self::create($dir.'/owner', $owned);
            if (!flock($owner, LOCK_EX | LOCK_NB)) {
                throw new RuntimeException();
            }
            for ($i = 0; $i < self::SHARDS; ++$i) {
                self::create($dir.'/store-'.$i, $owned);
            }
            for ($i = 0; $i < self::LOCKS; ++$i) {
                self::create($dir.'/lock-'.$i, $owned);
            }
            // 'n' is exclusive. Never open or delete a colliding segment.
            for ($attempt = 0; $attempt < 8; ++$attempt) {
                $key = random_int(1, 0x7fffffff);
                $segment = @shmop_open($key, 'n', 0600, self::SIZE);
                if ($segment) {
                    break;
                }
            }
            $nonce = random_bytes(32);
            if (!$segment || shmop_write($segment, $nonce, 0) !== 32) {
                throw new RuntimeException();
            }
            // Publish 4 bytes of SysV key, 32 of nonce and 32 of HMAC.
            $descriptor = pack('N', $key).$nonce;
            $bytes = $descriptor.self::signature($descriptor);
            if (fwrite($owner, $bytes) !== strlen($bytes) || !fflush($owner)
                || @fwrite(STDOUT, "ready\n") !== 6 || !fflush(STDOUT)) {
                throw new RuntimeException();
            }
            while (!feof(STDIN)) {
                if (fread(STDIN, 8192) === false) {
                    throw new RuntimeException();
                }
            }
        } finally {
            // SIGKILL or a crash can leave a segment and stale files. The OS
            // releases flock, so workers reject them. Never reclaim by key
            // from a stale descriptor, as the key may have been reused.
            umask($mask);
            $clean = !$segment || @shmop_delete($segment);
            foreach ($owned as $path => $file) {
                clearstatcache(true, $path);
                $entry = @lstat($path);
                $stat = fstat($file);
                if ($entry && $stat && $entry['dev'] === $stat['dev'] && $entry['ino'] === $stat['ino']) {
                    $clean = @unlink($path) && $clean;
                }
                fclose($file);
            }
            if (!$clean) {
                throw new RuntimeException();
            }
        }
    }

    public static function attach(string $dir): Shmop {
        $path = $dir.'/owner';
        clearstatcache(true, $path);
        $entry = @lstat($path);
        if (!$entry || ($entry['mode'] & 0170777) !== 0100600
            || $entry['uid'] !== posix_geteuid() || $entry['nlink'] !== 1) {
            throw new RuntimeException();
        }
        $owner = @fopen($path, 'rb');
        if (!$owner) {
            throw new RuntimeException();
        }
        try {
            $stat = fstat($owner);
            $bytes = fread($owner, 69); // Reject trailing bytes too.
            if (!$stat || $stat['dev'] !== $entry['dev'] || $stat['ino'] !== $entry['ino']
                || !$bytes || strlen($bytes) !== 68
                || !hash_equals(self::signature(substr($bytes, 0, 36)), substr($bytes, 36))) {
                throw new RuntimeException();
            }
            $key = unpack('Nkey', $bytes)['key'];
            // Key zero means IPC_PRIVATE (create even without IPC_CREAT).
            if ($key < 1 || $key > 0x7fffffff) {
                throw new RuntimeException();
            }
            $segment = @shmop_open($key, 'w', 0, 0);
            if (!$segment || shmop_size($segment) !== self::SIZE
                || shmop_read($segment, 0, 32) !== substr($bytes, 4, 32)) {
                throw new RuntimeException();
            }
            // Only an exclusive holder blocks this shared probe.
            if (flock($owner, LOCK_SH | LOCK_NB, $blocked) || !$blocked) {
                throw new RuntimeException();
            }
            return $segment;
        } finally {
            fclose($owner);
        }
    }
}

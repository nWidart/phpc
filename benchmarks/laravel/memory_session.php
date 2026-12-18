<?php
declare(strict_types=1);

// The long lock serializes updates to a session across the Laravel action.
// The short lock protects only the shared storage touched by one operation.
final class MemorySession implements SessionHandlerInterface
{
    private const LOCKS = MemoryOwner::LOCKS;
    private const STRIPES = MemoryOwner::SHARDS;
    private const SLOTS = 80;
    private const SIZE = 768;
    private const HEADER = 47; // state, id, unsigned expiry seconds and total length
    private const DATA = self::SIZE - self::HEADER;
    public const MAX_BYTES = 16384;
    private const LIVE = "\1";
    private const DELETED = "\2";
    private const DIRTY = 64; // One byte per stripe in the reserved header.

    // A best-effort contention hint per request lock, outside the data
    // and commit markers. Only flock grants ownership.
    private const WAITING = self::DIRTY + self::STRIPES;
    private ?int $yieldLock = null;
    private int $yieldUntil = 0;
    private $owner;
    private array $locks = [];
    private array $storage = [];
    private ?int $hash = null;
    private ?string $id = null;
    private bool $saved = false;

    public function __construct(private Shmop $memory, string $directory, private int $ttl)
    {
        if ($ttl <= 0 || shmop_size($memory) !== 4096 + self::STRIPES * self::SLOTS * self::SIZE) {
            throw new RuntimeException('Invalid session store');
        }
        // Open once at startup. Lazy opens put path lookup and descriptor
        // allocation on the hot path for every newly encountered lock.
        for ($i = 0; $i < self::LOCKS; ++$i) {
            $this->locks[$i] = self::openFile($directory.'/lock-'.$i);
        }
        $this->owner = self::openFile($directory.'/owner', 'rb');
        for ($i = 0; $i < self::STRIPES; ++$i) {
            $this->storage[$i] = self::openFile($directory.'/store-'.$i);
        }
    }

    private static function openFile(string $path, string $mode = 'r+')
    {
        $file = @fopen($path, $mode);
        if (!$file) {
            throw new RuntimeException('Session lock unavailable');
        }
        return $file;
    }

    public function open(string $path, string $name): bool { return true; }

    private function acquire($lock, ?int $request = null): void
    {
        $limit = hrtime(true) + 2_000_000_000;
        $short = $request === null;
        $retries = $short ? 4 : 0;
        while (!flock($lock, LOCK_EX | LOCK_NB, $blocked)) {
            if (!$blocked || hrtime(true) >= $limit) {
                throw new RuntimeException('Session lock unavailable');
            }
            if (!$short) {
                shmop_write($this->memory, "\1", self::WAITING + $request);
            }
            if (--$retries < 0) {
                usleep($short ? 10 : 50);
            }
        }
    }

    private function begin(string $id): void
    {
        if ($this->hash !== null || strlen($id) !== 40 || !ctype_alnum($id)) {
            throw new RuntimeException('Invalid session access');
        }
        $hash = crc32($id);
        $lock = $hash % self::LOCKS;
        // Do not immediately reacquire a contended lock ahead of sleepers.
        if ($lock === $this->yieldLock && hrtime(true) < $this->yieldUntil) {
            usleep(75);
        }
        $this->acquire($this->locks[$lock], $lock);
        $this->hash = $hash;
        $this->id = $id;
    }

    public function close(): bool
    {
        if ($this->hash !== null) {
            $lock = $this->hash % self::LOCKS;
            if (shmop_read($this->memory, self::WAITING + $lock, 1) !== "\0") {
                shmop_write($this->memory, "\0", self::WAITING + $lock);
                $this->yieldLock = $lock;
                $this->yieldUntil = hrtime(true) + 75_000;
            }
            if (!flock($this->locks[$lock], LOCK_UN)) {
                throw new RuntimeException('Session unlock failed');
            }
        }
        $this->hash = $this->id = null;
        return true;
    }

    // Laravel can render exceptions as HTTP responses. The probe must never
    // emit a response for an unsaved session or continue with a held lock.
    public function finish(): void
    {
        $this->close();
        if (!$this->saved) {
            throw new RuntimeException('Session not saved');
        }
        $this->saved = false;
    }

    private function put(int $offset, string $bytes): void
    {
        if (shmop_write($this->memory, $bytes, $offset) !== strlen($bytes)) {
            throw new RuntimeException('Incomplete session write');
        }
    }

    // Return the existing pages, replacement pages and original byte count.
    // Re-probe after acquiring the storage lock. A first read does not
    // reserve space for a new ID while the application is running.
    private function locate(int $stripe, int $need): array
    {
        $first = intdiv($this->hash, self::STRIPES) % self::SLOTS;
        $now = time();
        $old = $pages = [];
        $length = $expiry = null;
        $remaining = 0;
        for ($i = 0; $i < self::SLOTS; ++$i) {
            $offset = 4096 + ($stripe * self::SLOTS + ($first + $i) % self::SLOTS) * self::SIZE;
            $header = shmop_read($this->memory, $offset, self::HEADER);
            $state = $header[0];
            if ($state === "\0" || $state === self::DELETED) {
                if (count($pages) < $need) {
                    $pages[] = $offset;
                }
                if ($state === "\0" && count($pages) >= $need) {
                    break;
                }
                continue;
            }
            $meta = unpack('Nexpires/nlength', $header, 41);
            if ($state === "\3" || $meta['length'] > self::MAX_BYTES) {
                throw new RuntimeException('Invalid session record');
            }
            if ($meta['expires'] > $now) {
                if (substr($header, 1, 40) !== $this->id) {
                    continue;
                }
                if (!$old) {
                    $length = $meta['length'];
                    $expiry = $meta['expires'];
                    $remaining = max(1, intdiv($length + self::DATA - 1, self::DATA));
                }
                // Continuations use 4, 5, ... in the same probe order as the head.
                if ($state !== ($old ? chr(3 + count($old)) : self::LIVE)
                    || $meta['length'] !== $length || $meta['expires'] !== $expiry || !$remaining) {
                    throw new RuntimeException('Invalid session continuation');
                }
                $old[] = $offset;
                --$remaining;
            }
            if (count($pages) < $need) {
                $pages[] = $offset;
            }
            if ($old && !$remaining && count($pages) >= $need) {
                break;
            }
        }
        if ($remaining || count($pages) !== $need) {
            throw new RuntimeException('Incomplete record or insufficient session space');
        }
        return [$old, $pages, $length];
    }

    // null means read, false means delete, a string replaces the record.
    private function access(string|false|null $data, bool $fresh = false): string
    {
        $stripe = $this->hash % self::STRIPES;
        $lock = $this->storage[$stripe];
        $this->acquire($lock);
        try {
            if (flock($this->owner, LOCK_SH | LOCK_NB, $blocked) || !$blocked
                || shmop_read($this->memory, self::DIRTY + $stripe, 1) !== "\0") {
                throw new RuntimeException('Unavailable session stripe');
            }
            $need = is_string($data) ? max(1, intdiv(strlen($data) + self::DATA - 1, self::DATA)) : (int) ($data === null);
            [$old, $pages, $length] = $this->locate($stripe, $need);
            if ($data === null) {
                $result = '';
                foreach ($old as $offset) {
                    if ($length > 0) {
                        $result .= shmop_read($this->memory, $offset + self::HEADER, min(self::DATA, $length));
                        $length -= self::DATA;
                    }
                }
                return $result;
            }
            if ($fresh && $old) {
                throw new RuntimeException('Unexpected existing session after rotation');
            }
            // Only mutate after checking capacity. A crashed writer leaves
            // the entire stripe unavailable rather than exposing mixed pages.
            $this->put(self::DIRTY + $stripe, "\1");
            if (is_string($data)) {
                $meta = $this->id.pack('Nn', time() + $this->ttl, strlen($data));
                foreach ($pages as $i => $offset) {
                    $record = ($i ? chr(3 + $i) : self::LIVE).$meta.substr($data, $i * self::DATA, self::DATA);
                    $this->put($offset, str_pad($record, self::SIZE, "\0"));
                }
            }
            foreach ($old as $offset) {
                if (!in_array($offset, $pages, true)) {
                    $this->put($offset, str_pad(self::DELETED, self::SIZE, "\0"));
                }
            }
            $this->put(self::DIRTY + $stripe, "\0");
            return '';
        } finally {
            if (!flock($lock, LOCK_UN)) {
                throw new RuntimeException('Storage unlock failed');
            }
        }
    }

    public function read(string $id): string
    {
        $this->saved = false;
        $this->begin($id);
        return $this->access(null);
    }

    public function destroy(string $id): bool
    {
        if ($id !== $this->id) {
            throw new RuntimeException('Session destroy without ownership');
        }
        $this->access(false);
        return $this->close();
    }

    public function write(string $id, string $data): bool
    {
        if (strlen($data) > self::MAX_BYTES) {
            throw new RuntimeException('Session too large');
        }
        $fresh = $this->id === null;
        if ($fresh) {
            $this->begin($id);
        }
        if ($id !== $this->id) {
            throw new RuntimeException('Session write without ownership');
        }
        $this->access($data, $fresh);
        $this->saved = true;
        return $this->close();
    }

    public function gc(int $max_lifetime): int { return 0; }
}

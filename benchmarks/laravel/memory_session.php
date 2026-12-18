<?php
declare(strict_types=1);

// Test fixture for Laravel's 40-byte session IDs. Only the owner initializes
// the segment. Every worker opens independent descriptors for the same locks.
final class MemorySession implements SessionHandlerInterface
{
    private const STRIPES = 64;
    private const SLOTS = 80;
    private const SIZE = 768;
    private const HEADER = 47; // state, id, unsigned expiry seconds and length
    private const LIVE = "\1";
    private const DELETED = "\2";
    private const UPDATING = "\3";

    private $owner;
    private array $locks = [];
    private ?int $stripe = null;
    private ?string $id = null;
    private ?int $slot = null;
    private bool $saved = false;

    public function __construct(private Shmop $memory, string $directory, private int $ttl)
    {
        if ($ttl <= 0 || shmop_size($memory) !== 4096 + self::STRIPES * self::SLOTS * self::SIZE) {
            throw new RuntimeException('Invalid session store');
        }
        $this->owner = fopen($directory.'/owner', 'rb');
        for ($i = 0; $i < self::STRIPES; ++$i) {
            $lock = fopen($directory.'/lock-'.$i, 'r+');
            if (!$lock) {
                throw new RuntimeException('Missing session lock');
            }
            $this->locks[] = $lock;
        }
    }

    public function open(string $path, string $name): bool { return true; }

    public function close(): bool
    {
        if ($this->stripe !== null && !flock($this->locks[$this->stripe], LOCK_UN)) {
            throw new RuntimeException('Session unlock failed');
        }
        $this->stripe = $this->slot = $this->id = null;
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

    // Linear probing within one stripe. Never stop at a deleted slot, and
    // never evict a live session. Expired entries are reclaimed on access.
    private function locate(string $id): ?int
    {
        if ($this->stripe !== null || strlen($id) !== 40 || !ctype_alnum($id)) {
            throw new RuntimeException('Invalid session access');
        }
        $hash = crc32($id);
        $stripe = $hash % self::STRIPES;
        $first = intdiv($hash, self::STRIPES) % self::SLOTS;
        $limit = hrtime(true) + 2_000_000_000;
        while (!flock($this->locks[$stripe], LOCK_EX | LOCK_NB, $blocked)) {
            if (!$blocked || hrtime(true) >= $limit) {
                throw new RuntimeException('Session lock unavailable');
            }
            usleep(100);
        }
        $this->stripe = $stripe;
        // A dead owner releases its exclusive lock. Old workers must not
        // continue serving detached state alongside a replacement store.
        if (flock($this->owner, LOCK_SH | LOCK_NB, $blocked) || !$blocked) {
            throw new RuntimeException('Session owner unavailable');
        }
        $this->id = $id;
        $now = time();
        for ($i = 0; $i < self::SLOTS; ++$i) {
            $offset = 4096 + ($stripe * self::SLOTS + ($first + $i) % self::SLOTS) * self::SIZE;
            $header = shmop_read($this->memory, $offset, self::HEADER);
            if ($header[0] === "\0") {
                $this->slot ??= $offset;
                return null;
            }
            if ($header[0] === self::DELETED) {
                $this->slot ??= $offset;
                continue;
            }
            if ($header[0] !== self::LIVE) {
                throw new RuntimeException('Uncommitted session record');
            }
            $meta = unpack('Nexpires/nlength', $header, 41);
            if ($meta['length'] > self::SIZE - self::HEADER) {
                throw new RuntimeException('Invalid session length');
            }
            if ($meta['expires'] <= $now) {
                $this->slot ??= $offset;
                continue;
            }
            if (substr($header, 1, 40) === $id) {
                $this->slot = $offset;
                return $meta['length'];
            }
        }
        if ($this->slot === null) {
            throw new RuntimeException('Session stripe full');
        }
        return null;
    }

    public function read(string $id): string
    {
        $this->saved = false;
        $length = $this->locate($id);
        return $length ? shmop_read($this->memory, $this->slot + self::HEADER, $length) : '';
    }

    public function destroy(string $id): bool
    {
        if ($id !== $this->id || $this->slot === null) {
            throw new RuntimeException('Session destroy without ownership');
        }
        // Login and logout invalidate the old ID before generating a new one.
        // Never hold two stripes, even if both IDs hash to the same stripe.
        $this->put($this->slot, str_pad(self::DELETED, self::SIZE, "\0"));
        return $this->close();
    }

    public function write(string $id, string $data): bool
    {
        if (strlen($data) > self::SIZE - self::HEADER) {
            throw new RuntimeException('Session too large');
        }
        if ($this->id === null && $this->locate($id) !== null) {
            throw new RuntimeException('Unexpected existing session after rotation');
        }
        if ($id !== $this->id || $this->slot === null) {
            throw new RuntimeException('Session write without ownership');
        }
        // A process death in the middle must never publish a partial payload.
        $this->put($this->slot, self::UPDATING);
        $record = $id.pack('Nn', time() + $this->ttl, strlen($data)).$data;
        $this->put($this->slot + 1, str_pad($record, self::SIZE - 1, "\0"));
        $this->put($this->slot, self::LIVE);
        $this->saved = true;
        return $this->close();
    }

    public function gc(int $max_lifetime): int { return 0; }
}

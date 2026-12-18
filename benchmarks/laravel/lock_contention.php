<?php
// php -n benchmarks/laravel/lock_contention.php DIR
// DIR supplies memory_owner.php and memory_session.php from the revision under test.
declare(strict_types=1);

const WORKERS = 4;
const ITERATIONS = 200;
const WORK_US = 200;

function cases(): array {
    $colliding = $spread = $slots = $stripes = [];
    for ($i = 0; $i < 100_000; ++$i) {
        $id = sprintf('%040d', $i);
        $hash = crc32($id);
        $stripe = $hash % 64;
        $slot = intdiv($hash, 64) % 80;
        // Isolate contention on the old stripe from collisions in either
        // the old probe sequence's first slot or the finer lock mapping.
        if ($stripe === 0 && count($colliding) < WORKERS
            && !isset($slots[$slot]) && !isset($stripes[$hash % 512])) {
            $slots[$slot] = $stripes[$hash % 512] = true;
            $colliding[] = $id;
        } elseif ($stripe > 0 && $stripe <= WORKERS) {
            $spread[$stripe] = $id;
        }
        if (count($colliding) === WORKERS && count($spread) === WORKERS) {
            return [
                'same_stripe' => $colliding,
                'same_id' => array_fill(0, WORKERS, $colliding[0]),
                'spread' => array_values($spread),
            ];
        }
    }
    throw new RuntimeException('Could not select session IDs');
}

// Use a single monotonic deadline even if a child sends a partial line.
function receive($pipe, int $deadline): string {
    $line = '';
    $write = $except = null;
    while (($remaining = $deadline - hrtime(true)) > 0 && strlen($line) < 16_384) {
        $read = [$pipe];
        if (!stream_select($read, $write, $except, intdiv($remaining, 1_000_000_000),
            intdiv($remaining % 1_000_000_000, 1000))) {
            break;
        }
        $part = fgets($pipe, 16_385);
        if ($part === false) {
            break;
        }
        $line .= $part;
        if (str_ends_with($line, "\n")) {
            return substr($line, 0, -1);
        }
    }
    throw new RuntimeException('Child exited or timed out');
}

function barrier(string $message, string $command): void {
    if (fwrite(STDOUT, $message."\n") !== strlen($message) + 1 || !fflush(STDOUT)
        || receive(STDIN, hrtime(true) + 20_000_000_000) !== $command) {
        throw new RuntimeException('Worker barrier failed');
    }
}

function worker(string $dir, string $id, string $expected): void {
    $store = new MemorySession(MemoryOwner::attach($dir), $dir, 60);
    if (!stream_set_blocking(STDIN, false)) {
        throw new RuntimeException('Worker pipe setup failed');
    }
    $reads = $totals = [];
    barrier('ready', 'go');
    $start = hrtime(true);
    for ($i = 0; $i < ITERATIONS; ++$i) {
        $before = hrtime(true);
        $value = $store->read($id);
        $afterRead = hrtime(true);
        usleep(WORK_US);
        if (!$store->write($id, (string) ((int) $value + 1))) {
            throw new RuntimeException('Write failed');
        }
        $store->finish();
        $end = hrtime(true);
        $reads[] = $afterRead - $before;
        $totals[] = $end - $before;
    }

    // Nobody verifies until every worker has finished its timed loop.
    barrier(json_encode([$start, $end, $reads, $totals], JSON_THROW_ON_ERROR), 'check');
    $actual = $store->read($id);
    if (!$store->close() || $actual !== $expected) {
        throw new RuntimeException('Final count mismatch');
    }
}

final class Child {
    private $process;
    private array $pipes = [];

    public function __construct(string $source, array $env, string ...$args) {
        $this->process = proc_open([PHP_BINARY, '-n', __FILE__, $source, ...$args],
            [['pipe', 'r'], ['pipe', 'w'], ['file', '/dev/null', 'w']], $this->pipes, null, $env);
        if (!$this->process) {
            throw new RuntimeException('Child startup failed');
        }
        if (!stream_set_blocking($this->pipes[1], false)) {
            $this->stop();
            throw new RuntimeException('Child pipe setup failed');
        }
    }

    public function send(string $command): void {
        if (@fwrite($this->pipes[0], $command."\n") !== strlen($command) + 1) {
            throw new RuntimeException('Child input failed');
        }
    }

    public function line(int $deadline): string {
        return receive($this->pipes[1], $deadline);
    }

    public function ready(int $deadline): void {
        if ($this->line($deadline) !== 'ready') {
            throw new RuntimeException('Child initialization failed');
        }
    }

    // Always reap workers first. EOF on the owner's stdin triggers its cleanup.
    public function stop(bool $abort = false): bool {
        fclose($this->pipes[0]);
        fclose($this->pipes[1]);
        $deadline = hrtime(true) + 5_000_000_000;
        while (($status = proc_get_status($this->process))['running']) {
            if ($abort || hrtime(true) >= $deadline) {
                proc_terminate($this->process, 9);
                break;
            }
            usleep(1000);
        }
        proc_close($this->process);
        return $status['exitcode'] === 0;
    }
}

function percentilesUs(array $samples): array {
    sort($samples, SORT_NUMERIC);
    $result = [];
    foreach ([50, 95, 99, 100] as $p) {
        $result[$p === 100 ? 'max' : 'p'.$p] = $samples[(int) ceil(count($samples) * $p / 100) - 1] / 1000;
    }
    return $result;
}

function measure(string $source, array $ids): array {
    $dir = sys_get_temp_dir().'/phpc-contention-'.bin2hex(random_bytes(16));
    $env = ['APP_KEY' => bin2hex(random_bytes(16)), 'PHPC_SESSION_DIR' => $dir];
    $owner = null;
    $workers = $reads = $totals = [];
    $checking = false;
    if (!mkdir($dir, 0700)) {
        throw new RuntimeException('Private directory creation failed');
    }
    try {
        $owner = new Child($source, $env, '--owner');
        $owner->ready(hrtime(true) + 5_000_000_000);
        $counts = array_count_values($ids);
        foreach ($ids as $id) {
            $workers[] = new Child($source, $env, '--worker', $id, (string) ($counts[$id] * ITERATIONS));
        }
        $deadline = hrtime(true) + 5_000_000_000;
        foreach ($workers as $child) {
            $child->ready($deadline);
        }
        $deadline = hrtime(true) + 15_000_000_000;
        foreach ($workers as $child) {
            $child->send('go');
        }
        $first = PHP_INT_MAX;
        $last = 0;
        foreach ($workers as $child) {
            [$start, $end, $read, $total] = json_decode($child->line($deadline), true, flags: JSON_THROW_ON_ERROR);
            if (count($read) !== ITERATIONS || count($total) !== ITERATIONS || $end <= $start) {
                throw new RuntimeException('Invalid timing sample');
            }
            $first = min($first, $start);
            $last = max($last, $end);
            array_push($reads, ...$read);
            array_push($totals, ...$total);
        }
        foreach ($workers as $child) {
            $child->send('check');
        }
        $checking = true;
    } finally {
        $ok = true;
        foreach ($workers as $child) {
            $ok = $child->stop(!$checking) && $ok;
        }
        $clean = $owner === null || $owner->stop();
        if (!@rmdir($dir) || !$clean) {
            throw new RuntimeException('Owner cleanup failed');
        }
        if ($checking && !$ok) {
            throw new RuntimeException('Worker failed final count verification');
        }
    }

    return [
        'verified_counts' => array_map(fn ($n) => $n * ITERATIONS, array_values($counts)),
        'ops_per_second' => count($totals) * 1e9 / ($last - $first),
        // read() includes lock acquisition, lookup and any payload copy.
        'read_us' => percentilesUs($reads),
        'read_through_finish_us' => percentilesUs($totals),
    ];
}

if ($argc === 3 || $argc === 5) {
    try {
        require $argv[1].'/memory_owner.php';
        require $argv[1].'/memory_session.php';
        $dir = getenv('PHPC_SESSION_DIR');
        if ($argc === 3 && $argv[2] === '--owner') {
            MemoryOwner::serve($dir);
        } elseif ($argc === 5 && $argv[2] === '--worker') {
            worker($dir, $argv[3], $argv[4]);
        } else {
            exit(1);
        }
        exit(0);
    } catch (Throwable) {
        // Never forward child output, environment or exception arguments.
        exit(1);
    }
}

if ($argc !== 2 || !is_file($argv[1].'/memory_owner.php') || !is_file($argv[1].'/memory_session.php')) {
    fwrite(STDERR, "Usage: php -n benchmarks/laravel/lock_contention.php DIR\n");
    exit(1);
}

$report = ['workers' => WORKERS, 'iterations_per_worker' => ITERATIONS, 'work_us' => WORK_US];
try {
    foreach (cases() as $name => $ids) {
        $report['cases'][$name] = measure($argv[1], $ids);
    }
    echo json_encode($report, JSON_THROW_ON_ERROR | JSON_PRETTY_PRINT), "\n";
} catch (Throwable $error) {
    fwrite(STDERR, ($name ?? 'setup').': '.$error->getMessage()."\n");
    exit(1);
}

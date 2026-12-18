<?php
// Test-only Laravel worker. auth.py supplies a private connected stream.
declare(strict_types=1);

use Illuminate\Auth\GenericUser;
use Illuminate\Auth\SessionGuard;
use Illuminate\Contracts\Auth\Authenticatable;
use Illuminate\Contracts\Auth\UserProvider;
use Illuminate\Contracts\Http\Kernel;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\Facade;
use Symfony\Component\HttpFoundation\Response;

$timed = $argv === [$argv[0], '--auth-timed'];
$owner = $argv === [$argv[0], '--memory-owner'];
$memoryMode = getenv('PHPC_SESSION_MEMORY');
$padding = getenv('PHPC_SESSION_PADDING');
if ($padding !== false && (!$memoryMode || !ctype_digit($padding) || (int) $padding > 15360)) {
    exit(2);
}
$padding = substr(str_repeat('abcdefghij', intdiv((int) $padding + 9, 10)), 0, (int) $padding);
if (($memoryMode !== false && ($memoryMode !== '1' || !getenv('PHPC_SESSION_DIR')))
    || ($owner && !$memoryMode)
    || (!$owner && !$timed && $argv !== [$argv[0], '--auth']) || !getenv('APP_KEY') || !getenv('PHPC_STATE_DIR')) {
    exit(2);
}
define('LARAVEL_START', microtime(true));
require __DIR__.'/vendor/autoload.php';

// Only loginUsingId and session restoration are supported.
final class ProbeUsers implements UserProvider {
    public function retrieveById($identifier) {
        return in_array($identifier, [1, 2], true)
            ? new GenericUser(['id' => $identifier, 'remember_token' => null]) : null;
    }

    public function retrieveByToken($identifier, $token) { throw new LogicException(); }
    public function updateRememberToken(Authenticatable $user, $token) { throw new LogicException(); }
    public function retrieveByCredentials(array $credentials) { throw new LogicException(); }
    public function validateCredentials(Authenticatable $user, array $credentials) { throw new LogicException(); }
    public function rehashPasswordIfRequired(Authenticatable $user, array $credentials, bool $force = false) {
        throw new LogicException();
    }
}

final class ProbeScope {
    public bool $used = false;
}

// Pin the private directory for this worker's lifetime. Laravel treats a
// missing session file as a guest, so detect a lost directory before dispatch.
function sessionDirectoryId(string $path): array {
    clearstatcache(true, $path);
    $stat = @lstat($path);
    if (!$stat || ($stat['mode'] & 0170000) !== 0040000  // Directory, never a symlink.
        || ($stat['mode'] & 0777) !== 0700 || $stat['uid'] !== posix_geteuid()
        // Recheck access on every request, including ACL changes.
        || !(function_exists('posix_access')
            ? posix_access($path, POSIX_R_OK | POSIX_W_OK | POSIX_X_OK)
            : is_readable($path) && is_writable($path) && is_executable($path))) {
        throw new RuntimeException();
    }
    return [$stat['dev'], $stat['ino']];
}

function readRequest(string $line): Request {
    if (!preg_match('~\A(GET /(?:who|private|fail)|POST /(?:login/[12]|logout)) HTTP/1\.1\r\n\z~', $line, $match)
        || fgets(STDIN, 128) !== "Host: localhost\r\n"
        || fgets(STDIN, 128) !== "Accept: application/json\r\n") {
        throw new RuntimeException();
    }
    [$method, $path] = explode(' ', $match[1]);
    $server = ['HTTP_HOST' => 'localhost', 'HTTP_ACCEPT' => 'application/json'];
    if ($method === 'POST') {
        $header = fgets(STDIN, 4096);
        if (!$header || !preg_match('/\AX-XSRF-TOKEN: ([a-zA-Z0-9+\/=]+)\r\n\z/', $header, $token)) {
            throw new RuntimeException();
        }
        $server['HTTP_X_XSRF_TOKEN'] = $token[1];
    }
    $cookies = [];
    $header = fgets(STDIN, 8192);
    if ($header && preg_match('/\ACookie: laravel-session=([^;\s]+); XSRF-TOKEN=([^;\s]+)\r\n\z/', $header, $jar)) {
        $cookies = ['laravel-session' => rawurldecode($jar[1]), 'XSRF-TOKEN' => rawurldecode($jar[2])];
        $header = fgets(STDIN, 3);
    }
    if ($header !== "\r\n") {
        throw new RuntimeException();
    }
    return Request::create($path, $method, cookies: $cookies, server: $server);
}

try {
    $app = require __DIR__.'/bootstrap/app.php';
    $kernel = $app->make(Kernel::class);
    $kernel->bootstrap();
    $memory = null;
    $sessionDir = getenv('PHPC_SESSION_DIR');
    if ($sessionDir !== false) {
        if (!str_starts_with($sessionDir, '/') || is_link(rtrim($sessionDir, '/'))) {
            throw new RuntimeException();
        }
        $sessionDir = realpath($sessionDir);
        foreach ([__DIR__, getenv('PHPC_STATE_DIR')] as $private) {
            $root = realpath($private);
            if (!$sessionDir || !$root || str_starts_with($sessionDir.'/', $root.'/')
                || str_starts_with($root.'/', $sessionDir.'/')) {
                throw new RuntimeException();
            }
        }
        $directoryId = sessionDirectoryId($sessionDir);
        if ($memoryMode) {
            require __DIR__.'/memory_owner.php';
            if ($owner) {
                MemoryOwner::serve($sessionDir);
                exit(0);
            }
            require __DIR__.'/memory_session.php';
            $memory = new MemorySession(MemoryOwner::attach($sessionDir), $sessionDir,
                60 * $app['config']->get('session.lifetime'));
            $app['session']->extend('probe-memory', static fn () => $memory);
        }
        // The probe owns cleanup. Never sweep arbitrary files or log session paths.
        $app['config']->set([
            'session.driver' => $memory ? 'probe-memory' : 'file', 'session.files' => $sessionDir,
            'session.lottery' => [0, 100], 'logging.default' => 'null',
        ]);
    }
    $app['config']->set('auth.providers.users', ['driver' => 'probe']);
    Auth::provider('probe', static fn () => new ProbeUsers());
    $app->scoped(ProbeScope::class);

    $action = static function (Request $request, ProbeScope $scope, ?string $id = null) use ($padding) {
        $guard = Auth::guard('web');
        if (!$guard instanceof SessionGuard || $guard !== app('auth.driver')
            || $guard->user() !== $request->user() || $scope->used || $scope !== app(ProbeScope::class)) {
            throw new LogicException('Request state mismatch');
        }
        $scope->used = true;
        $session = $request->session();
        $before = $guard->id();
        $oldId = $session->getId();
        $visit = $session->increment('visits');
        if ($padding !== '') {
            if ($visit === 1) {
                $session->put('padding', $padding);
            } elseif ($session->get('padding') !== $padding) {
                throw new LogicException('Session payload mismatch');
            }
            $request->attributes->set('paddingBytes', strlen($padding));
        }
        if ($id !== null) {
            $guard->loginUsingId((int) $id);
        } elseif ($request->is('logout')) {
            $guard->logout();
            $session->invalidate();
            $session->regenerateToken();
        } elseif ($request->is('fail')) {
            abort(409, "Conflict for $before");
        }
        return ['before' => $before, 'after' => $request->user()?->getAuthIdentifier(),
            'visit' => $visit, 'rotated' => $oldId !== $session->getId()];
    };
    $router = $app['router'];
    $router->get('who', $action)->middleware('web');
    $router->post('login/{id}', $action)->middleware('web');
    $router->get('private', $action)->middleware(['web', 'auth']);
    $router->get('fail', $action)->middleware(['web', 'auth']);
    $router->post('logout', $action)->middleware(['web', 'auth']);

    // Keep diagnostic I/O off the response path. No headers or client data
    // are recorded. The paced driver caps each worker at 1,000 scenarios.
    $timings = '';
    while (($line = fgets(STDIN, 128)) !== false) {
        if ($timed) {
            $usage = getrusage();
            $start = hrtime(true);
        }
        $request = readRequest($line);
        if ($sessionDir !== false && sessionDirectoryId($sessionDir) !== $directoryId) {
            throw new RuntimeException();
        }
        try {
            $response = $kernel->handle($request);
            $memory?->finish();
        } finally {
            $memory?->close();
        }
        if ($timed) {
            $handled = hrtime(true);
        }
        $kernel->terminate($request, $response);
        if ($timed) {
            $terminated = hrtime(true);
        }

        // StartSession saved the session. Discard the live attributes,
        // both caches of the session guard, and per-request resolutions.
        $request->session()->flush();
        $app['cookie']->flushQueuedCookies();
        $app['auth']->forgetGuards();
        $app->forgetInstance('auth.driver');
        $app->forgetScopedInstances();
        Facade::clearResolvedInstances();

        $status = $response->getStatusCode();
        $body = $response->getContent();
        $response->headers->set('Content-Length', (string) strlen($body));
        if ($padding !== '' && $request->attributes->has('paddingBytes')) {
            $response->headers->set('X-Probe-Padding', (string) $request->attributes->get('paddingBytes'));
        }
        $reason = $status === 419 ? 'Page Expired' : Response::$statusTexts[$status];
        $bytes = "HTTP/1.1 $status $reason\r\n".$response->headers."\r\n".$body;
        while ($bytes !== '') {
            $n = fwrite(STDOUT, $bytes);
            if (!$n) {
                throw new RuntimeException();
            }
            $bytes = substr($bytes, $n);
        }
        if ($timed) {
            $done = hrtime(true);
            $end = getrusage();
            $cpuUs = 1000000 * ($end['ru_utime.tv_sec'] + $end['ru_stime.tv_sec']
                - $usage['ru_utime.tv_sec'] - $usage['ru_stime.tv_sec'])
                + $end['ru_utime.tv_usec'] + $end['ru_stime.tv_usec']
                - $usage['ru_utime.tv_usec'] - $usage['ru_stime.tv_usec'];
            $timings .= pack('P*', $handled - $start, $terminated - $handled, $done - $terminated, $cpuUs * 1000);
            if (strlen($timings) > 32 * 18 * 1001) {
                throw new RuntimeException();
            }
        }
    }
    if ($timed && file_put_contents(getenv('PHPC_STATE_DIR').'/timings.bin', $timings) !== strlen($timings)) {
        throw new RuntimeException();
    }
    if (!feof(STDIN)) {
        throw new RuntimeException();
    }
} catch (Throwable $error) {
    fwrite(STDERR, 'Worker failed at line '.$error->getLine()."\n");
    exit(1);
}

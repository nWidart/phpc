<?php
// Private pipe protocol for check_encryption.py. Load only Composer, never app state.
declare(strict_types=1);

use Illuminate\Cookie\Middleware\EncryptCookies;
use Illuminate\Encryption\Encrypter;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Cookie;
use Symfony\Component\HttpFoundation\Response;

const VALUES = [
    'XSRF-TOKEN' => 'token+/%=',
    'laravel-session' => '0123456789012345678901234567890123456789',
    'custom_name' => "café\0".'a long cookie with several blocks of data after the name prefix',
    'prefs[items][0]' => '0',
    'prefs[empty]' => '',
];

function issue(EncryptCookies $middleware, array $plain = []): array
{
    $response = new Response();
    $original = [];
    foreach (VALUES as $name => $value) {
        $cookie = $name === 'XSRF-TOKEN'
            ? new Cookie($name, $value, 2100000000, '/test', 'example.test', secure: true,
                httpOnly: false, raw: true, sameSite: 'none', partitioned: true)
            : new Cookie($name, $value);
        $original[$name] = clone $cookie;
        $response->headers->setCookie($cookie);
    }
    $result = $middleware->handle(Request::create('/'), fn () => $response);
    $wire = [];
    foreach ($result->headers->getCookies() as $cookie) {
        $name = $cookie->getName();
        $wire[$name] = $cookie->getValue();
        if ((array) $cookie !== (array) $original[$name]->withValue($wire[$name])) {
            throw new RuntimeException('Changed cookie attributes');
        }
        if (($wire[$name] === VALUES[$name]) !== in_array($name, $plain, true)) {
            throw new RuntimeException('Unexpected encryption exclusion');
        }
    }
    if (array_keys($wire) !== array_keys(VALUES)) {
        throw new RuntimeException('Changed cookie names');
    }
    return $wire;
}

function readCookies(EncryptCookies $middleware, array $wire, array $expected): void
{
    $request = Request::create('/', cookies: $wire);
    $actual = null;
    $middleware->handle($request, function ($request) use (&$actual) {
        $actual = $request->cookies->all();
        return new Response();
    });
    if ($actual !== $expected) {
        $line = debug_backtrace(DEBUG_BACKTRACE_IGNORE_ARGS, 1)[0]['line'];
        fwrite(STDERR, "check_encryption.php:$line\n");
        exit(1);
    }
}

function payload(string $cookie): array
{
    return json_decode(base64_decode($cookie, true), true, flags: JSON_THROW_ON_ERROR);
}

function verify(Encrypter $cipher, string $previous, array $batch): void
{
    [$old, $first, $again, $rotated, $excluded, $reset] = $batch;
    $middleware = new EncryptCookies($cipher);
    readCookies($middleware, $first, VALUES);
    readCookies($middleware, $again, VALUES);
    readCookies($middleware, $rotated, VALUES);
    $ivs = array_map(fn ($value) => base64_decode(payload($value)['iv'], true),
        [...array_values($first), ...array_values($again), ...array_values($rotated)]);
    if (count(array_unique($ivs)) !== count($ivs)) {
        throw new RuntimeException('Repeated IV');
    }
    $nulls = array_fill_keys(array_keys(VALUES), null);
    readCookies($middleware, $old, $nulls);
    $cipher->previousKeys([$previous]);
    readCookies($middleware, $old, VALUES);
    readCookies($middleware, $first, VALUES);
    $cipher->previousKeys([]);
    readCookies($middleware, $old, $nulls);

    readCookies($middleware, ['xsrf-token' => $first['XSRF-TOKEN']], ['xsrf-token' => null]);
    $nested = ['items' => [$first['prefs[items][0]'], $first['prefs[empty]']], 'empty' => $first['prefs[empty]']];
    readCookies($middleware, ['prefs' => $nested], ['prefs' => ['items' => ['0', null], 'empty' => '']]);
    $nested['items'][] = 'broken';
    readCookies($middleware, ['prefs' => $nested], ['prefs' => null]);

    // Corrupt the MAC or ciphertext independently under the original name.
    // Keep the prefix and padding intact so neither can mask a missing MAC check.
    $packet = payload($first['custom_name']);
    $badMac = $packet;
    $badMac['mac'][0] = $badMac['mac'][0] === '0' ? '1' : '0';
    $bytes = base64_decode($packet['value'], true);
    $bytes[-33] = $bytes[-33] ^ "\x01";
    $packet['value'] = base64_encode($bytes);
    foreach (['', '!invalid!', base64_encode('{'), base64_encode('{}'),
              base64_encode(json_encode($badMac, JSON_UNESCAPED_SLASHES)),
              base64_encode(json_encode($packet, JSON_UNESCAPED_SLASHES))] as $bad) {
        readCookies($middleware, ['custom_name' => $bad], ['custom_name' => null]);
    }

    $middleware->disableFor('laravel-session');
    EncryptCookies::except('XSRF-TOKEN');
    readCookies($middleware, $excluded, VALUES);
    EncryptCookies::flushState();
    readCookies($middleware, $reset, VALUES);
}

// Exactly one compact CBC packet should hit both native helpers. The
// noncanonical JSON must still decrypt and every other case uses Laravel.
function checkCodec(Encrypter $cipher): void
{
    $message = ["binary\0" => "\xff/", 'count' => 42];
    json_decode('[');
    $packet = $cipher->encrypt($message);
    if (json_last_error() !== JSON_ERROR_NONE) {
        throw new RuntimeException('JSON error after encoding');
    }
    json_decode('[');
    if ($cipher->decrypt($packet) !== $message || json_last_error() !== JSON_ERROR_NONE) {
        throw new RuntimeException('Invalid serialized round trip');
    }

    $fields = payload($packet);
    $legacy = $fields;
    unset($legacy['tag']);
    foreach ([$legacy, array_reverse($fields), $fields + ['extra' => true]] as $other) {
        if ($cipher->decrypt(base64_encode(json_encode($other, JSON_THROW_ON_ERROR))) !== $message) {
            throw new RuntimeException('Noncanonical payload failed');
        }
    }
    $key = $cipher->getKey();
    $custom = new class($key, 'AES-256-CBC') extends Encrypter {};
    foreach ([[$cipher, str_repeat('x', 8192)], [new Encrypter($key, 'AES-256-GCM'), 'gcm'],
              [$custom, 'subclass']] as [$engine, $plain]) {
        if ($engine->decryptString($engine->encryptString($plain)) !== $plain) {
            throw new RuntimeException('Fallback round trip failed');
        }
    }
}

try {
    if (stream_isatty(STDOUT) || extension_loaded('phpc') !== ($argv[2] === 'build')) {
        throw new RuntimeException('Expected private driver and matching runtime');
    }
    require $argv[1].'/vendor/autoload.php';
    [[$key, $previous], $batch] = json_decode(stream_get_contents(STDIN), true, flags: JSON_THROW_ON_ERROR);
    $previous = hex2bin($previous);
    $cipher = new Encrypter(hex2bin($key), 'AES-256-CBC');
    if ($argv[3] === 'codec') {
        checkCodec($cipher);
        echo '"ok"';
    } elseif ($argv[3] === 'issue') {
        $old = issue(new EncryptCookies(new Encrypter($previous, 'AES-256-CBC')));
        $middleware = new EncryptCookies($cipher);
        $first = issue($middleware);
        $again = issue($middleware);
        $cipher->previousKeys([$previous]);
        $rotated = issue($middleware);
        $cipher->previousKeys([]);
        $middleware->disableFor('laravel-session');
        EncryptCookies::except('XSRF-TOKEN');
        $excluded = issue($middleware, ['laravel-session', 'XSRF-TOKEN']);
        EncryptCookies::flushState();
        $reset = issue($middleware, ['laravel-session']);
        echo json_encode([$old, $first, $again, $rotated, $excluded, $reset], JSON_THROW_ON_ERROR);
    } else {
        verify($cipher, $previous, $batch);
        echo '"ok"';
    }
} catch (Throwable $error) {
    if ($error->getFile() === __FILE__) {
        fwrite(STDERR, 'check_encryption.php:'.$error->getLine()."\n");
    }
    exit(1);
}

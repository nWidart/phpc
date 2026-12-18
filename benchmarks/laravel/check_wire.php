<?php
// Compare stdout under stock PHP -n and PHP -n with the reusable extension.
declare(strict_types=1);

use Symfony\Component\HttpFoundation\Cookie;
use Symfony\Component\HttpFoundation\HeaderBag;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\HttpFoundation\ResponseHeaderBag;

if ($argc !== 2) {
    fwrite(STDERR, "Usage: php -n check_wire.php APP_ROOT\n");
    exit(2);
}
require $argv[1].'/vendor/autoload.php';

const FIXED_DATE = 'Sat, 01 Jan 2000 00:00:00 GMT';
const CACHE_LINE = "Cache-Control: no-cache, private\r\n";
const DATE_LINE = 'Date:          '.FIXED_DATE."\r\n";

function check(string $case, string $actual, string $expected): void {
    if ($actual !== $expected) {
        throw new AssertionError("$case failed");
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES), "\n";
}

function checkHeaders(): void {
    $bag = new HeaderBag();
    check('empty', (string) $bag, '');
    $bag->set('x_Z', 'discard');
    $bag->set('X-z', ['first', 'second']);
    $bag->set('x-Z', '0', false);
    $bag->set('a', ['', null, '007']);
    // Even a key with no values contributes to the padding width.
    $bag->set('Longest', []);
    check('mixed', (string) $bag, "A:       \r\nA:       \r\nA:       007\r\n".
        "X-Z:     first\r\nX-Z:     second\r\nX-Z:     0\r\n");
    $bag->remove('LONGEST');
    $bag->set('a', []);
    check('narrow', (string) $bag, "X-Z: first\r\nX-Z: second\r\nX-Z: 0\r\n");

    // Some numeric strings become integer array keys. ksort compares them numerically.
    $bag->replace(['10' => '010', '2' => '0', '01' => '1', '1e2' => '100']);
    check('numeric', (string) $bag, "01:  1\r\n2:   0\r\n10:  010\r\n1e2: 100\r\n");
    $bag = new class(['Hidden' => 'discard']) extends HeaderBag {
        public function all(?string $key = null): array {
            return ['x-iD' => ['visible']];
        }
    };
    check('override all', (string) $bag, "X-ID: visible\r\n");
}

function checkJson(): void {
    $body = '{"currency":"EUR","total":3699}';
    $response = new Response($body, 200, ['Content-Type' => 'application/json', 'Date' => FIXED_DATE]);
    $response->setProtocolVersion('1.1');
    $bag = $response->headers;
    $bag->setCookie(new Cookie('theme', 'a + b', secure: true, httpOnly: false));
    $bag->setCookie(new Cookie('lang', 'fr'));
    $base = CACHE_LINE."Content-Type:  application/json\r\n".DATE_LINE;
    $lang = "Set-Cookie:    lang=fr; path=/; httponly; samesite=lax\r\n";
    $headers = $base."Set-Cookie:    theme=a%20%2B%20b; path=/; secure; samesite=lax\r\n".$lang;
    foreach (['initial', 'repeat'] as $case) {
        check("$case headers", (string) $bag, $headers);
        check("$case response", (string) $response, "HTTP/1.1 200 OK\r\n".$headers."\r\n".$body);
    }

    $bag->setCookie(new Cookie('theme', 'dark'));
    $bag->set('x_MiX', ['one', 'two']);
    $bag->set('X-mix', ['', '0'], false);
    $headers = $base."Set-Cookie:    theme=dark; path=/; httponly; samesite=lax\r\n".$lang.
        "X-Mix:         one\r\nX-Mix:         two\r\nX-Mix:         \r\nX-Mix:         0\r\n";
    check('mutated headers', (string) $bag, $headers);
    $response->setStatusCode(201)->setContent('{}');
    check('created', (string) $response, "HTTP/1.1 201 Created\r\n".$headers."\r\n{}");

    $bag->removeCookie('theme');
    $bag->set('X-MIX', 'new');
    $bag->set('10', 'ten');
    $bag->set('2', 'two');
    $headers = "2:             two\r\n10:            ten\r\n".$base.$lang."X-Mix:         new\r\n";
    check('removed cookie', (string) $bag, $headers);
    $response->setStatusCode(404, 'Missing')->setContent('0');
    check('custom status', (string) $response, "HTTP/1.1 404 Missing\r\n".$headers."\r\n0");

    $bag->replace(['Date' => FIXED_DATE]);
    $response->setStatusCode(204)->setContent('');
    check('no content', (string) $response, "HTTP/1.1 204 No Content\r\n".CACHE_LINE.DATE_LINE."\r\n");
}

function checkOverrides(): void {
    $bag = new class(['Date' => FIXED_DATE, 'X-Call' => '0']) extends ResponseHeaderBag {
        public int $calls = 0;

        public function getCookies(string $format = self::COOKIES_FLAT): array {
            $this->set('X-Call', (string) ++$this->calls);
            return [new Cookie('call', (string) $this->calls)];
        }
    };
    $bag->setCookie(new Cookie('hidden', 'discard'));
    $response = new class('discard', 200, $bag) extends Response {
        public function getContent(): string {
            return 'call '.$this->headers->get('X-Call');
        }
    };
    // all() snapshots the ordinary headers before getCookies(). getContent() runs afterwards.
    check('override cookies', (string) $bag, CACHE_LINE.DATE_LINE.
        "Set-Cookie:    call=1; path=/; httponly; samesite=lax\r\nX-Call:        0\r\n");
    check('override response', (string) $response, "HTTP/1.0 200 OK\r\n".CACHE_LINE.DATE_LINE.
        "Set-Cookie:    call=2; path=/; httponly; samesite=lax\r\nX-Call:        1\r\n\r\ncall 2");
    check('cookie calls', (string) $bag->calls, '2');
}

function checkCookieMutation(): void {
    // Even an exact ResponseHeaderBag can run user code while stringifying cookies.
    $bag = new ResponseHeaderBag(['Date' => FIXED_DATE, 'Content-Type' => 'application/json']);
    $cookie = new class('first', 'one') extends Cookie {
        public ResponseHeaderBag $bag;
        public int $calls = 0;

        public function __toString(): string {
            ++$this->calls;
            $this->bag->removeCookie('second');
            $this->bag->set('Content-Type', 'text/plain');
            return parent::__toString();
        }
    };
    $cookie->bag = $bag;
    $bag->setCookie($cookie);
    $bag->setCookie(new Cookie('second', 'two'));
    $first = "Set-Cookie:    first=one; path=/; httponly; samesite=lax\r\n";
    check('cookie snapshot', (string) $bag, CACHE_LINE."Content-Type:  application/json\r\n".DATE_LINE.
        $first."Set-Cookie:    second=two; path=/; httponly; samesite=lax\r\n");
    check('after cookie mutation', (string) $bag, CACHE_LINE."Content-Type:  text/plain\r\n".DATE_LINE.$first);
    check('cookie casts', (string) $cookie->calls, '2');
}

try {
    checkHeaders();
    checkJson();
    checkOverrides();
    checkCookieMutation();
} catch (Throwable $error) {
    $detail = $error instanceof AssertionError && $error->getFile() === __FILE__
        ? $error->getMessage() : $error::class.' at '.basename($error->getFile()).':'.$error->getLine();
    fwrite(STDERR, $detail."\n");
    exit(1);
}

<?php
// Compare stdout under stock PHP and a reusable build. No application bootstrap.
declare(strict_types=1);

use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Exception\BadRequestException;
use Symfony\Component\HttpFoundation\ServerBag;

if ($argc !== 2) {
    fwrite(STDERR, "Usage: php -n check_request.php APP_ROOT\n");
    exit(2);
}

require $argv[1].'/vendor/autoload.php';

const JSON_SERVER = ['HTTP_ACCEPT' => 'application/json', 'HTTP_HOST' => 'localhost'];

function check(string $case, array $actual, array $expected): void {
    if ($actual !== $expected) {
        throw new AssertionError("$case failed");
    }
    echo $case, ' ', json_encode($actual, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES), "\n";
}

function checkSimple(): void {
    $default = Request::create('/quote');
    check('defaults', [$default->getMethod(), $default->getRequestUri(), $default->headers->get('accept'),
        $default->cookies->all()], ['GET', '/quote', 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8', []]);

    $cookies = ['session' => 'imaginary+cookie=', 'zero' => '0'];
    $request = Request::create('/quote', 'GET', cookies: $cookies, server: JSON_SERVER);
    $server = $request->server->all();
    // Keep types and insertion order, but omit the actual clock readings.
    foreach (['REQUEST_TIME', 'REQUEST_TIME_FLOAT'] as $key) {
        $server[$key] = get_debug_type($server[$key]);
    }
    check('simple server', $server, [
        'SERVER_NAME' => 'localhost', 'SERVER_PORT' => 80, 'HTTP_HOST' => 'localhost',
        'HTTP_USER_AGENT' => 'Symfony', 'HTTP_ACCEPT' => 'application/json',
        'HTTP_ACCEPT_LANGUAGE' => 'en-us,en;q=0.5', 'HTTP_ACCEPT_CHARSET' => 'ISO-8859-1,utf-8;q=0.7,*;q=0.7',
        'REMOTE_ADDR' => '127.0.0.1', 'SCRIPT_NAME' => '', 'SCRIPT_FILENAME' => '',
        'SERVER_PROTOCOL' => 'HTTP/1.1', 'REQUEST_TIME' => 'int', 'REQUEST_TIME_FLOAT' => 'float',
        'PATH_INFO' => '', 'REQUEST_METHOD' => 'GET', 'REQUEST_URI' => '/quote', 'QUERY_STRING' => '',
    ]);
    check('simple headers', $request->headers->all(), [
        'host' => ['localhost'], 'user-agent' => ['Symfony'], 'accept' => ['application/json'],
        'accept-language' => ['en-us,en;q=0.5'], 'accept-charset' => ['ISO-8859-1,utf-8;q=0.7,*;q=0.7'],
    ]);
    check('simple bags', [$request::class, $request->cookies->all(), $request->query->all(),
        $request->request->all(), $request->attributes->all(), $request->files->all()],
        [Request::class, $cookies, [], [], [], []]);

    $request->cookies->remove('zero');
    $request->server->set('HTTP_ACCEPT', 'text/plain');
    $request->headers->set('Host', 'changed.test');
    $next = Request::create('/quote', 'GET', cookies: $cookies, server: JSON_SERVER);
    check('fresh request', [$request->headers->get('accept'), $request->server->getHeaders()['HOST'],
        $next->headers->get('accept'), $next->getHost(), $next->cookies->all()],
        ['application/json', 'localhost', 'application/json', 'localhost', $cookies]);

    $r = Request::create('/quote', 'GET', server: JSON_SERVER, content: '0');
    check('GET with content', [$r->getContent(), $r->cookies->all()], ['0', []]);
}

function checkPaths(): void {
    foreach ([
        ['', '/', '/', '/'],
        ['relative/path', 'relative/path', '/relative/path', 'relative/path'],
        ['/a:b#fragment', '/a:b', '/a:b', 'a:b'],
        ["/a\0b", '/a_b', '/a_b', 'a_b'],
        ['/%GG/%2/%00', '/%GG/%2/%00', '/%GG/%2/%00', "%GG/%2/\0"],
        ['/it%65ms/a%2Fb%252Fc+%20///', '/it%65ms/a%2Fb%252Fc+%20///', '/it%65ms/a%2Fb%252Fc+%20///', 'items/a/b%2Fc+ '],
    ] as [$uri, $raw, $path, $decoded]) {
        $r = Request::create($uri, 'GET', server: JSON_SERVER);
        check('path '.json_encode($uri, JSON_UNESCAPED_SLASHES),
            [$r->getRequestUri(), $r->getPathInfo(), $r->decodedPath()], [$raw, $path, $decoded]);
    }

    $query = 'x=a+b&y=%2B&amp;z[]=1&z[]=2';
    $r = Request::create("/quote?$query#ignored", server: JSON_SERVER);
    check('raw query', [$r->getRequestUri(), $r->server->get('QUERY_STRING'), $r->query->all()],
        ["/quote?$query", $query, ['x' => 'a b', 'y' => '+', 'z' => ['1', '2']]]);
    $r = Request::create('https://fiction:pretend@other.test:8443/path?x=old&y=%2F', 'get',
        ['x' => 'a b', 'z' => '+'], server: JSON_SERVER);
    check('absolute URI', [$r->getSchemeAndHttpHost(), $r->getRequestUri(), $r->query->all(),
        $r->getUser(), $r->getPassword()], ['https://other.test:8443', '/path?x=a+b&y=%2F&z=%2B',
        ['x' => 'a b', 'y' => '/', 'z' => '+'], 'fiction', 'pretend']);

    foreach (['/a\\b', "/a\rb", "/a\nb", "/a\tb", ' /a', '/a ', "/a\0", '1bad:x', 'http:/a',
        'http://example.test:99999/', '//bad host/path'] as $uri) {
        try {
            Request::create($uri, 'GET', server: JSON_SERVER);
            throw new AssertionError('Accepted invalid URI '.json_encode($uri));
        } catch (BadRequestException $error) {
            check('invalid URI', [$uri, $error::class], [$uri, BadRequestException::class]);
        }
    }
}

function checkPatterns(): void {
    $request = Request::create('https://example.test/a%2Fb?z=2&a=1');
    check('decoded and full paths', [
        $request->is('a/b'), $request->is('a%2Fb'), $request->is('a/*'),
        $request->fullUrlIs('https://example.test/a%2Fb?a=1&z=2'), $request->fullUrlIs('a/b'),
    ], [true, false, true, true, false]);
    $request->headers->set('Host', 'changed.test');
    $request->server->set('QUERY_STRING', 'new=3');
    check('live url', [
        $request->fullUrlIs('https://changed.test/*?new=3'), $request->fullUrlIs('https://example.test/*'),
    ], [true, false]);
    check('pattern alternatives', [
        $request->is(), $request->is('missing', 'a/b'), $request->is(['other', 'a/*']),
        $request->is(pattern: 'a/b'), $request->fullUrlIs(['https://changed.test/*']),
    ], [false, true, true, true, true]);
    $custom = new class extends Request {
        public function decodedPath() { return 'overridden'; }
        public function fullUrl() { return 'custom://host'; }
    };
    check('pattern overrides', [$custom->is('overridden'), $custom->fullUrlIs('custom:*')], [true, true]);
}

function checkMethods(): void {
    $form = 'application/x-www-form-urlencoded';
    foreach (['GET' => null, 'HEAD' => null, 'OPTIONS' => null, 'POST' => $form, 'PUT' => $form,
        'DELETE' => $form, 'QUERY' => $form, 'PATCH' => null] as $method => $type) {
        $params = ['p' => 'a b'];
        $body = $type !== null || $method === 'PATCH';
        $r = Request::create('/quote?q=1', strtolower($method), $params, server: JSON_SERVER, content: "a\0b");
        check($method, [$r->getMethod(), $r->getRequestUri(), $r->query->all(), $r->request->all(),
            $r->headers->get('content-type'), $r->getContent()],
            [$method, $body ? '/quote?q=1' : '/quote?q=1&p=a+b', $body ? ['q' => '1'] : ['q' => '1'] + $params,
                $body ? $params : [], $type, "a\0b"]);
    }
    $r = Request::create('/quote', 'POST', server: [
        'CONTENT_TYPE' => 'application/json', 'CONTENT_LENGTH' => '7', 'CONTENT_MD5' => 'imaginary',
        'HTTP_X_TAG' => ['a', 'b'], 'HTTP_X-Value' => 'old', 'HTTP_X_VALUE' => 'new',
        'REQUEST_TIME' => 123, 'REQUEST_TIME_FLOAT' => 123.5, 'REQUEST_URI' => '/ignored',
    ], content: '{"a":1}');
    check('explicit fields', [$r->getRequestUri(), $r->json()->all(), $r->headers->get('content-type'), $r->headers->get('content-length'),
        $r->headers->get('content-md5'), $r->headers->all('x-tag'), $r->headers->get('x-value'),
        $r->server->get('REQUEST_TIME'), $r->server->get('REQUEST_TIME_FLOAT')],
        ['/quote', ['a' => 1], 'application/json', '7', 'imaginary', ['a', 'b'], 'new', 123, 123.5]);
}

function checkHeaders(): void {
    $bag = new ServerBag([
        42 => 'ignored', 'http_host' => 'ignored', 'HTTP_' => '', 'HTTP_7' => 'seven',
        'HTTP_Mix-Ed' => ['a', 'b'], 'HTTP_X_NULL' => null, 'HTTP_X_EMPTY' => '',
        'CONTENT_TYPE' => '', 'CONTENT_LENGTH' => '0', 'CONTENT_MD5' => null, 'CONTENT_OTHER' => 'ignored',
    ]);
    $expected = ['' => '', 7 => 'seven', 'Mix-Ed' => ['a', 'b'], 'X_NULL' => null, 'X_EMPTY' => '',
        'CONTENT_LENGTH' => '0', 'CONTENT_MD5' => null];
    $headers = $bag->getHeaders();
    check('odd headers', $headers, $expected);
    $headers['Mix-Ed'][] = 'local';
    $bag->remove('HTTP_X_NULL');
    $bag->set('CONTENT_LENGTH', 0);
    $bag->set('HTTP_CONTENT_TYPE', 'text/plain');
    unset($expected['X_NULL']);
    $expected['CONTENT_LENGTH'] = 0;
    $expected['CONTENT_TYPE'] = 'text/plain';
    check('mutated headers', $bag->getHeaders(), $expected);
    $bag->replace(['HTTP_CONTENT_TYPE' => 'old', 'CONTENT_TYPE' => 'new', 'CONTENT_MD5' => '']);
    check('replaced headers', $bag->getHeaders(), ['CONTENT_TYPE' => 'new']);
}

function checkAuthorization(): void {
    $basic = 'bAsIc '.base64_encode('fiction:make:believe');
    $user = ['PHP_AUTH_USER' => 'fiction', 'PHP_AUTH_PW' => 'make:believe'];
    $bearer = 'Bearer imaginary';
    $digest = 'Digest username="fiction"';
    foreach ([
        [['PHP_AUTH_USER' => 'fiction'], ['PHP_AUTH_USER' => 'fiction', 'PHP_AUTH_PW' => '',
            'AUTHORIZATION' => 'Basic '.base64_encode('fiction:')]],
        [['HTTP_AUTHORIZATION' => $basic], ['AUTHORIZATION' => $basic] + $user],
        [['HTTP_AUTHORIZATION' => 'Basic !!!'], ['AUTHORIZATION' => 'Basic !!!']],
        [['REDIRECT_HTTP_AUTHORIZATION' => $basic], $user + ['AUTHORIZATION' => 'Basic '.substr($basic, 6)]],
        [['REDIRECT_HTTP_AUTHORIZATION' => $bearer], ['AUTHORIZATION' => $bearer]],
        [['HTTP_AUTHORIZATION' => $bearer, 'REDIRECT_HTTP_AUTHORIZATION' => $basic], ['AUTHORIZATION' => $bearer]],
        [$user + ['HTTP_AUTHORIZATION' => $bearer], ['AUTHORIZATION' => $bearer] + $user],
        [['HTTP_AUTHORIZATION' => $digest], ['AUTHORIZATION' => $digest, 'PHP_AUTH_DIGEST' => $digest]],
    ] as $index => [$server, $expected]) {
        check("authorization $index", (new ServerBag($server))->getHeaders(), $expected);
    }
    $bag = new ServerBag(['REDIRECT_HTTP_AUTHORIZATION' => $digest]);
    check('digest first', $bag->getHeaders(), ['PHP_AUTH_DIGEST' => $digest, 'AUTHORIZATION' => $digest]);
    check('digest stored', [$bag->get('PHP_AUTH_DIGEST'), $bag->getHeaders()], [$digest, []]);
}

final class CustomRequest extends Request {
    public function initialize(array $query = [], array $request = [], array $attributes = [], array $cookies = [],
        array $files = [], array $server = [], $content = null): void {
        $attributes['custom'] = $server['REQUEST_URI'];
        parent::initialize($query, $request, $attributes, $cookies, $files, $server, $content);
    }
}

function checkOverrides(): void {
    $bag = new class(['HTTP_HOST' => 'example.test']) extends ServerBag {
        public function all(?string $key = null): array { return []; }
    };
    check('server subclass', $bag->getHeaders(), ['HOST' => 'example.test']);
    $r = CustomRequest::create('/quote', 'GET', server: JSON_SERVER);
    check('request subclass', [$r::class, $r->attributes->all()], [CustomRequest::class, ['custom' => '/quote']]);

    Request::setFactory(function ($query, $request, $attributes, $cookies, $files, $server, $content) {
        $attributes['factory'] = $server['HTTP_ACCEPT'];
        return new CustomRequest($query, $request, $attributes, $cookies, $files, $server, $content);
    });
    try {
        $r = Request::create('/quote', 'GET', cookies: ['test' => 'demo'], server: JSON_SERVER);
        check('factory', [$r::class, $r->attributes->all(), $r->cookies->all()],
            [CustomRequest::class, ['factory' => 'application/json', 'custom' => '/quote'], ['test' => 'demo']]);
    } finally {
        Request::setFactory(null);
    }
    check('factory reset', [Request::create('/quote', server: JSON_SERVER)::class], [Request::class]);
}

try {
    checkSimple();
    checkPaths();
    checkPatterns();
    checkMethods();
    checkHeaders();
    checkAuthorization();
    checkOverrides();
} catch (Throwable $error) {
    $detail = $error instanceof AssertionError && $error->getFile() === __FILE__
        ? $error->getMessage() : $error::class.' at '.basename($error->getFile()).':'.$error->getLine();
    fwrite(STDERR, $detail."\n");
    exit(1);
}

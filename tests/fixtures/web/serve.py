"""Run with the matching phpc SDK. Optionally supply a disposable Laravel skeleton."""
import base64
from contextlib import contextmanager
from http.client import HTTPConnection
import os
from pathlib import Path
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

PHPC = Path(sys.argv[1]).resolve()
SECRET = "preview-secret-should-stay-external"
COLD = b"building web executable"
WARM = b"reusing compiled web build"


def request(port, path="/"):
    client = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        client.request("GET", path)
        response = client.getresponse()
        data = response.read()
        assert response.status == 200, (path, response.status)
        return data
    finally:
        client.close()


@contextmanager
def process(app, env, *args):
    with subprocess.Popen([PHPC, "serve", "--port", "0", *args], cwd=app, env=env,
                          start_new_session=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)


def ready(child):
    assert select.select([child.stdout], [], [], 180)[0], "no readiness message"
    line = child.stdout.readline()
    match = re.fullmatch(rb"Listening on http://127\.0\.0\.1:(\d+)\n", line)
    assert match, (line, child.communicate(timeout=10))
    return int(match[1])


def stop(child):
    child.send_signal(signal.SIGINT)
    output, errors = child.communicate(timeout=15)
    assert not output and child.returncode == 0, (output, errors)
    assert SECRET.encode() not in errors
    return errors


def fails(app, env, message, *args):
    result = subprocess.run([PHPC, "serve", *args], cwd=app, env=env, capture_output=True,
                            timeout=90)
    assert result.returncode and not result.stdout and message in result.stderr, result
    assert SECRET.encode() not in result.stderr


def plain(root, env):
    app = root / "plain"
    public = app / "public"
    public.mkdir(parents=True)
    (app / "composer.json").write_text('{"name":"example/plain"}')
    subprocess.run(["composer", "dump-autoload", "--no-plugins", "--no-scripts"],
                   cwd=app, env=env, check=True)
    entry = public / "index.php"
    source = "<?php require __DIR__.'/../vendor/autoload.php'; echo 'hello', $_SERVER['DOCUMENT_ROOT'];"
    entry.write_text(source)
    (app / ".env").write_text("API_KEY=" + SECRET)
    css = public / "app.css"
    css.write_text("body{}")
    cache = Path(env["XDG_CACHE_HOME"])
    # Kill the actual build after it has a scratch directory, before publish.
    with process(app, env) as child:
        deadline = time.monotonic() + 60
        while not list(cache.glob("phpc-serve/*/building-*")):
            assert child.poll() is None and time.monotonic() < deadline
            time.sleep(.01)
        os.killpg(child.pid, signal.SIGINT)
        assert not child.communicate(timeout=10)[0] and child.returncode
    assert not list(cache.rglob("sha256"))
    with process(public, env) as first, process(app, env, "--workers", "1") as second:
        a, b = ready(first), ready(second)
        assert a != b and request(a) == request(b) == b"hello/__phpc__/public"
        assert request(a, "/app.css") == b"body{}"
        fails(app, env, b"in use", "--port", str(a))
        logs = stop(first) + stop(second)
        assert logs.count(COLD) == logs.count(WARM) == 1, logs
    before, = cache.rglob("sha256")
    entry.write_text("<?php broken (")
    fails(app, env, b"cannot parse", "--port", "0")
    assert list(cache.rglob("sha256")) == [before]
    entry.write_text(source)
    with process(app, env) as child:
        assert request(ready(child)) == b"hello/__phpc__/public"
        assert WARM in stop(child)
    # Edit after the key was captured. Never publish under the old identity.
    old = set(cache.glob("phpc-serve/*/building-*"))
    css.write_text("intermediate{}")
    with process(app, env) as child:
        deadline = time.monotonic() + 60
        while not set(cache.glob("phpc-serve/*/building-*")) - old:
            assert child.poll() is None and time.monotonic() < deadline
            time.sleep(.01)
        css.write_text("html{}")
        output, errors = child.communicate(timeout=90)
        assert not output and child.returncode and b"inputs changed" in errors, errors
    assert list(cache.rglob("sha256")) == [before]
    with process(app, env) as child:
        assert request(ready(child), "/app.css") == b"html{}"
        assert COLD in stop(child)
    entry.write_text(source.replace("hello", "world"))
    with process(app, env) as child:
        assert request(ready(child)) == b"world/__phpc__/public"
        assert COLD in stop(child)
    (app / "static").mkdir()
    (app / "static/app.css").write_text("p{}")
    with process(app, env, "--entry", "public/index.php", "--public-root", "static") as child:
        port = ready(child)
        assert request(port) == b"world/__phpc__/static"
        assert request(port, "/app.css") == b"p{}"
        assert COLD in stop(child)
    with process(app, env, "-d", "precision=12") as child:
        assert request(ready(child)) == b"world/__phpc__/public"
        assert COLD in stop(child)
    loader = app / "vendor/composer/ClassLoader.php"
    loader.write_bytes(loader.read_bytes() + b"\n// changed dependency\n")
    with process(app, env) as child:
        assert request(ready(child)) == b"world/__phpc__/public"
        assert COLD in stop(child)
    print("Composer preview passed", flush=True)


def native_packages(root, env):
    app = root / "selection"
    public = app / "public"
    public.mkdir(parents=True)
    lib = app / "lib"
    lib.mkdir()
    (app / "composer.json").write_text("""
        {"name":"demo/app","require":{"demo/lib":"1.0.0"},
         "repositories":[{"type":"path","url":"lib","options":{"symlink":false}},{"packagist.org":false}]}
    """)
    (lib / "composer.json").write_text("""
        {"name":"demo/lib","version":"1.0.0","autoload":{"files":["sum.php"]}}
    """)
    (lib / "sum.php").write_text("""<?php declare(strict_types=1);
function total(array $items): int {
    $sum = 0;
    foreach ($items as $item) { $sum += $item; }
    return $sum;
}
""")
    (public / "index.php").write_text("""<?php
require __DIR__.'/../vendor/autoload.php';
$native = false;
foreach (get_extension_funcs('phpc') as $name) {
    if (str_ends_with($name, 'phpc_native_0')) { $native = true; }
}
echo total([13, 29]), ' ', (int) $native;
""")
    subprocess.run(["composer", "install", "--no-plugins", "--no-scripts", "--no-interaction"],
                   cwd=app, env=env, check=True)
    selected = dict(env, PHPC_NATIVE_VENDOR="demo/lib")
    for settings, value, log in [(env, b"42 0", COLD), (selected, b"42 1", COLD),
                                 (env, b"42 0", WARM), (selected, b"42 1", WARM)]:
        with process(app, settings) as child:
            body = request(ready(child))
            assert body == value, body
            assert log in stop(child)
    print("Vendor selection preview passed", flush=True)


def laravel(root, fixture, env):
    app = root / "laravel"
    shutil.copytree(fixture, app, symlinks=True, ignore=shutil.ignore_patterns(
        ".env*", ".git", "node_modules", "storage"))
    (app / ".env").write_text("APP_KEY=" + SECRET)
    env.update(APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(),
               APP_ENV="production", PHPC_STATE_DIR=str(root / "state"),
               SESSION_DRIVER="file", CACHE_STORE="file", DB_CONNECTION="sqlite")
    trust = "--trust-laravel"
    fails(app, env, b"--trust-laravel")
    view = app / "resources/views/welcome.blade.php"
    for expected in [COLD, WARM, COLD]:
        with process(app, env, trust) as child:
            port = ready(child)
            page = request(port)
            link = re.search(rb'href="[^"]*?(/build/[^"]+\.css)"', page)
            assert link and request(port, link[1].decode())
            assert (b"view changed" in page) == ("view changed" in view.read_text())
            assert expected in stop(child)
        if expected == WARM:
            view.write_text(view.read_text() + "<b>view changed</b>")
    assert len(list((root / "state/releases").iterdir())) == 2
    (app / "public/build/manifest.json").unlink()
    fails(app, env, b"npm run build", trust)
    for site in Path(env["XDG_CACHE_HOME"]).rglob("site"):
        assert env["APP_KEY"].encode() not in site.read_bytes()
    print("Laravel preview passed", flush=True)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    env = dict(os.environ, XDG_CACHE_HOME=str(root / "cache"), COMPOSER_DISABLE_NETWORK="1",
               COMPOSER_HOME=str(root / "home"), COMPOSER_ALLOW_SUPERUSER="1", API_KEY=SECRET)
    env.pop("PHPC_NATIVE_VENDOR", None)
    plain(root, env)
    native_packages(root, env)
    if len(sys.argv) > 2:
        laravel(root, Path(sys.argv[2]), env)
    for output in (root / "cache").rglob("*"):
        if output.is_file():
            assert SECRET.encode() not in output.read_bytes()

"""Compare a relocated web executable with a stock, installed Laravel skeleton."""
import base64
from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import select
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
QUOTE = HERE.parents[2] / "examples/frameworks/laravel"
PHP = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve() / "bin/php"
HOST = "127.0.0.1:8123"

# Application routes only. Keep the original public/index.php, welcome view,
# providers, bootstrap, middleware and configuration.
ROUTES = r"""
Route::get('/form', fn () => view('form'));
Route::post('/save', function () {
    session(['value' => request('value')]);
    return redirect('/result');
});
Route::get('/result', fn () => response()->json([
    'value' => session('value'),
    'driver' => config('session.driver'),
    'key' => hash('sha256', config('app.key')),
    'db' => \Illuminate\Support\Facades\DB::scalar('select label from fixture'),
]));
"""


@contextmanager
def serve(command, cwd, env, log, stock=False):
    with log.open("ab") as errors:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE if stock else errors)
        try:
            stream = process.stderr if stock else process.stdout
            assert select.select([stream], [], [], 40)[0], "startup timed out"
            line = stream.readline()
            match = re.search(rb"http://127\.0\.0\.1:(\d+)", line)
            assert match, (line, log.read_text()[-1500:])
            yield int(match[1])
        finally:
            process.terminate()
            process.wait(10)


def request(port, path, jar, status=200, form=None):
    headers = {"Host": HOST, "Cookie": "; ".join(f"{k}={v}" for k, v in jar.items())}
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    client = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        client.request("POST" if form else "GET", path, urlencode(form) if form else None, headers)
        res = client.getresponse()
        body = res.read()
        assert res.status == status, (path, status, res.status, body[:180])
        for cookie in res.headers.get_all("Set-Cookie", []):
            jar.update({k: v.value for k, v in SimpleCookie(cookie).items()})
        return res.getheader("Content-Type"), res.getheader("Location"), body
    finally:
        client.close()


def exercise(start, env, quote):
    result = []
    clients = [{}, {}]
    with start() as port:
        page = request(port, "/", clients[0])
        assert b'font-face' in page[2] and b'rel="stylesheet"' in page[2]
        result.append(page)
        links = re.findall(rb'(?:href|src)="http://127.0.0.1:8123(/build/[^"]+)"', page[2])
        for ext in (b".css", b".js", b".woff2"):
            assert any(link.endswith(ext) for link in links), ext
        for url in sorted(set(links)):
            result.append(request(port, url.decode(), {})[2])
        result.append(request(port, "/missing", {}, 404))
        if quote:
            response = request(port, "/quote", clients[0])
            assert b"3699 cents (EUR)" in response[2]
            result.append(response)
        tokens = []
        for jar in clients:
            form = request(port, "/form", jar)[2]
            tokens.append(re.search(rb'name="_token" value="([^"]+)"', form)[1].decode())
        assert tokens[0] != tokens[1]
        request(port, "/save", clients[1], 419, {"_token": tokens[0], "value": "cross-client"})
        assert json.loads(request(port, "/result", clients[1])[2])["value"] is None
        for jar, token, value in zip(clients, tokens, ["Alice", "Bob"]):
            redirect = request(port, "/save", jar, 302, {"_token": token, "value": value})
            assert redirect[1] == f"http://{HOST}/result"
            result.append(redirect)

        def returning(port):
            for jar, value in zip(clients, ["Alice", "Bob"]):
                response = request(port, "/result", jar)
                assert json.loads(response[2]) == {
                    "value": value, "driver": env["SESSION_DRIVER"], "db": "existing",
                    "key": hashlib.sha256(env["APP_KEY"].encode()).hexdigest(),
                }
                result.append(response)
        returning(port)
    with start() as port:
        returning(port)
    return result


def check(compiler, fixture, root, quote):
    work = root / "build"
    app = work / "app"
    live = root / "moved"
    live.mkdir()
    shutil.copytree(fixture, app, symlinks=True, ignore=shutil.ignore_patterns("node_modules", ".git"))
    routes = app / "routes/web.php"
    with routes.open("a") as out:
        out.write(ROUTES)
        if quote:
            shutil.copytree(QUOTE / "app", app / "app", dirs_exist_ok=True)
            shutil.copy(QUOTE / "resources/views/quote.blade.php", app / "resources/views")
            out.write(r"Route::get('/quote', \App\Http\Controllers\QuoteController::class)"
                      r"->middleware(\App\Http\Middleware\QuoteCurrency::class);")
    (app / "resources/views/form.blade.php").write_text('<form method="post" action="/save">@csrf</form>')
    if quote:
        subprocess.run(["composer", "--no-plugins", "--no-scripts", "dump-autoload",
                        "--no-dev", "--classmap-authoritative"], cwd=app, check=True)

    db = live / "existing.sqlite"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            create table fixture(label text);
            insert into fixture values ('existing');
            create table sessions(id text primary key, user_id integer, ip_address text,
                user_agent text, payload text, last_activity integer);
        """)
    env = dict(PATH="", APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(),
               APP_ENV="production", APP_DEBUG="false", LOG_CHANNEL="stderr",
               SESSION_DRIVER="database" if quote else "file", CACHE_STORE="file",
               DB_CONNECTION="sqlite", DB_DATABASE=str(db))
    stock = [PHP, "-n", "-S", "127.0.0.1:0", "-t", "public"]
    expected = exercise(lambda: serve(stock, app, env, work / "stock.log", True), env, quote)

    marker = "BUILD_ONLY_" + os.urandom(16).hex()
    # Fail the build if the trusted compiler sees runtime credentials or
    # cached configuration. A boot marker must stay inside the staging copy.
    with routes.open("a") as out:
        out.write("""
if (str_starts_with((string) getenv('APP_KEY'), 'BUILD_ONLY_') || is_file(base_path('.env'))) {
    throw new Exception('build environment leaked into Laravel');
}
if (PHP_SAPI === 'cli') {
    file_put_contents(base_path('bootstrap/cache/compiler-ran'), 'yes');
}
""")
    (app / ".env").write_text(f"APP_KEY={marker}\n")
    (app / "bootstrap/cache/config.php").write_text(f"<?php throw new Exception('{marker}');")
    inputs = [app / name for name in ["bootstrap/app.php", "public/index.php", "bootstrap/cache/config.php"]]
    original = [p.read_bytes() for p in inputs]
    built = subprocess.check_output([compiler, "build", "--web", "--trust-laravel", "-o", "../site"],
                                    cwd=app, env=dict(os.environ, APP_KEY=marker, TMPDIR=str(work)))
    print(built.decode(), flush=True)
    assert (b"2 native functions" if quote else b"0 native functions") in built
    assert [p.read_bytes() for p in inputs] == original
    assert not (app / "bootstrap/cache/compiler-ran").exists()
    site = (work / "site").rename(live / "site")
    assert marker.encode() not in site.read_bytes()
    shutil.rmtree(work)
    state = root.parent / "state"
    old_releases = set((state / "releases").glob("*"))
    sessions = state / "storage/framework/sessions"
    old_sessions = set(sessions.glob("*"))
    command = [site, "--port", "0"]
    if sys.platform == "darwin" and shutil.which("sandbox-exec"):
        profile = f'(version 1)(allow default)(deny file-read* (subpath "{work}") (subpath "{fixture}"))'
        command = [shutil.which("sandbox-exec"), "-p", profile, *command]
    for missing in ("APP_KEY", "PHPC_STATE_DIR"):
        invalid = dict(env, PHPC_STATE_DIR=str(state))
        invalid.pop(missing)
        failed = subprocess.run(command, cwd=live, env=invalid, capture_output=True, timeout=40)
        assert failed.returncode and missing.encode() in failed.stderr and not failed.stdout, failed

    log = live / "server.log"
    runtime = dict(env, PHPC_STATE_DIR=str(state), PHPC_TRACE="1")
    actual = exercise(lambda: serve(command, live, runtime, log), env, quote)
    assert len(actual) == len(expected)
    for i, (got, want) in enumerate(zip(actual, expected)):
        assert got == want, (i, str(got)[:220], str(want)[:220])
    trace = [s for s in log.read_text().splitlines() if s.startswith("phpc_native_")]
    assert trace == (["phpc_native_1 native", "phpc_native_0 native"] if quote else []), trace
    new_releases = set((state / "releases").iterdir())
    assert old_releases <= new_releases
    release, = new_releases - old_releases
    assert re.fullmatch("[0-9a-f]{64}", release.name)
    assert {p.name for p in state.rglob("*.php")} == {"services.php", "packages.php"}
    assert (release / "packages.php").is_file() and (release / "services.php").is_file()
    assert not list((release / "views").iterdir())
    with sqlite3.connect(db) as conn:
        assert not conn.execute("select 1 from sqlite_master where name='migrations'").fetchall()
        assert bool(conn.execute("select count(*) from sessions").fetchone()[0]) == quote
    assert bool(set(sessions.iterdir()) - old_sessions) != quote
    print(f"Matched stock PHP, {env['SESSION_DRIVER']} sessions, {len(trace)} native calls", flush=True)


if __name__ == "__main__":
    compiler, fixture = map(lambda arg: Path(arg).resolve(), sys.argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        for quote in [False, True]:
            root = Path(tmp).resolve() / ("quote" if quote else "welcome")
            root.mkdir()
            check(compiler, fixture, root, quote)

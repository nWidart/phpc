#!/usr/bin/env python3
"""Check and time persistent phpc web workers against fresh request lifecycles.

build    installs the pinned Symfony or Laravel fixture and builds two web
         executables from it: public/index.php (fresh lifecycle) and
         public/worker.php (examples/workers/symfony.php or laravel.php, one
         boot per worker).
verify   sends the same request sequence to both with one worker each and
         requires identical responses, then counts kernel boots.
measure  runs closed-loop clients against both executables and any external
         server, such as PHP-FPM behind a proxy, and writes raw samples to a
         private JSON file. It reports no result by itself.
"""

import argparse
import http.client
import json
import multiprocessing as mp
import os
import platform
import re
import shutil
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.parse
from http.cookies import SimpleCookie
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ENTRY = ROOT / "examples/workers/symfony.php"
SECRET = "phpc-worker-fixture-secret"
BOOT = "phpc fixture kernel created"
# laravel/laravel v13.11.0, installed with the repository's Laravel lock file.
SKELETON = "v13.11.0"
LOCK = ROOT / "examples/frameworks/laravel/composer.lock"
LARAVEL_BOOT = "phpc fixture application booted"
LARAVEL_KEY = "base64:" + "cGhwYy13b3JrZXItZml4dHVyZS1rZXktMzItYnl0ZXM="

# Vendor resources with PHP-like tags that strict web packaging refuses to
# classify. The fixture never loads them.
UNUSED = [
    "vendor/psr/log/README.md",
    "vendor/symfony/error-handler/Resources/bin/patch-type-declarations",
    "vendor/symfony/framework-bundle/Resources/config/routing/errors.xml",
    "vendor/symfony/framework-bundle/Resources/config/routing/webhook.xml",
    "vendor/symfony/framework-bundle/Resources/config/schema/symfony-1.0.xsd",
    "vendor/symfony/routing/Loader/schema/routing/routing-1.0.xsd",
    "vendor/symfony/runtime/Internal/autoload_runtime.template",
    "vendor/symfony/var-dumper/Resources/bin/var-dump-server",
]

BOUNDARY = "phpc-worker"
UPLOAD = (
    f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"note\"\r\n\r\nhello\r\n"
    f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.bin\"\r\n"
    f"Content-Type: application/octet-stream\r\n\r\na\0b\r\n--{BOUNDARY}--\r\n"
).encode()

# (method, target, headers, body). "session" requests replay the cookie jar.
SEQUENCE = [
    ("GET", "/halls/3?x=1", {"Cookie": "theme=dark", "X-Forwarded-Proto": "https"}, b""),
    ("GET", "/halls/4", {}, b""),
    ("HEAD", "/halls/5", {}, b""),
    ("POST", "/echo", {"Content-Type": "application/x-www-form-urlencoded"}, b"a=1&b%5B%5D=2"),
    ("POST", "/echo", {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}, UPLOAD),
    ("PUT", "/echo", {"Content-Type": "text/plain"}, b"raw body"),
    ("GET", "/halls/abc", {}, b""),
    ("GET", "/fail", {}, b""),
    ("GET", "/away", {}, b""),
    ("GET", "/session", {}, b""),
    ("GET", "/session", {}, b""),
    ("GET", "/halls/6", {}, b""),
]
LOAD = ("GET", "/halls/3", {}, b"")

# Laravel requests come from client "a", client "b" or no client (None). Each
# client keeps a cookie jar and the CSRF token of its last /form response,
# which replaces {token} in its request body.
FORM = {"Content-Type": "application/x-www-form-urlencoded"}
JSON = {"Content-Type": "application/json", "Accept": "application/json"}
LARAVEL_UPLOAD = (
    f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"_token\"\r\n\r\n{{token}}\r\n"
    f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"note\"\r\n\r\nhello\r\n"
    f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.bin\"\r\n"
    f"Content-Type: application/octet-stream\r\n\r\na\0b\r\n--{BOUNDARY}--\r\n"
).encode()
LARAVEL_SEQUENCE = [
    ("a", "GET", "/visit", {}, b""),
    ("b", "GET", "/visit", {}, b""),
    ("a", "GET", "/visit", {}, b""),
    ("a", "GET", "/form", {}, b""),
    ("a", "POST", "/form", FORM, b"_token={token}&name=x"),
    ("b", "GET", "/form", {}, b""),
    ("a", "GET", "/form", {}, b""),
    ("a", "GET", "/form", {}, b""),
    ("a", "POST", "/form", FORM, b"_token={token}&name=alice"),
    ("b", "GET", "/state", {}, b""),
    ("a", "GET", "/form", {}, b""),
    ("a", "POST", "/form", JSON, b'{"_token":"{token}","name":""}'),
    ("a", "POST", "/login", FORM, b"_token={token}&id=1"),
    ("b", "GET", "/state", {}, b""),
    ("a", "GET", "/state", {}, b""),
    ("b", "GET", "/cookie", {}, b""),
    ("a", "GET", "/state", {}, b""),
    ("b", "GET", "/state", {}, b""),
    ("a", "GET", "/share", {}, b""),
    ("b", "GET", "/page", {}, b""),
    (None, "GET", "/missing", {}, b""),
    (None, "GET", "/denied", {}, b""),
    (None, "GET", "/fail", {}, b""),
    (None, "GET", "/fail", {"Accept": "application/json"}, b""),
    ("a", "GET", "/form", {}, b""),
    ("a", "POST", "/upload", {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}, LARAVEL_UPLOAD),
    ("b", "HEAD", "/state", {}, b""),
    ("b", "GET", "/locale", {}, b""),
    ("b", "GET", "/state", {}, b""),
    (None, "GET", "/transaction", {}, b""),
    (None, "GET", "/user", {}, b""),
    ("a", "GET", "/form", {}, b""),
    ("a", "POST", "/logout", FORM, b"_token={token}"),
    ("a", "GET", "/state", {}, b""),
]
# /locale changes configuration and /transaction leaves a transaction open.
# The worker retires after each and boots again.
LARAVEL_RETIRES = {"/locale", "/transaction"}
LARAVEL_LOAD = ("GET", "/state", {}, b"")


def run(command, **kwargs):
    print("+", " ".join(map(str, command)), flush=True)
    subprocess.run(command, check=True, **kwargs)


def build(args):
    if args.framework == "laravel":
        return build_laravel(args)
    out = args.out.resolve()
    out.mkdir(parents=True)
    app = out / "app"
    shutil.copytree(HERE / "app", app)
    run([args.composer, "install", "--no-dev", "--no-plugins", "--no-scripts", "--no-interaction",
         "--classmap-authoritative"], cwd=app)
    # The runtime's Composer plugin stays disabled. Generate its loader the
    # same way, with the default runtime class and project directory.
    template = (app / "vendor/symfony/runtime/Internal/autoload_runtime.template").read_text()
    loader = (template.replace("%runtime_class%", "'Symfony\\\\Component\\\\Runtime\\\\SymfonyRuntime'")
              .replace("%runtime_options%", "['project_dir' => dirname(__DIR__)]"))
    (app / "vendor/autoload_runtime.php").write_text(loader)
    for name in UNUSED:
        (app / name).unlink()
    shutil.copy(ENTRY, app / "public/worker.php")
    for name, entry in (("fresh", "public/index.php"), ("worker", "public/worker.php")):
        run([args.phpc, "build", "--web", "--composer", entry, "-o", out / name], cwd=app)
    print(f"Built {out / 'fresh'} and {out / 'worker'}")


def build_laravel(args):
    out = args.out.resolve()
    out.mkdir(parents=True)
    app = out / "app"
    # The same skeleton and lock as examples/frameworks/setup.sh. Composer
    # scripts stay disabled, so no .env file is created.
    run([args.composer, "create-project", "--no-install", "--no-scripts", "--no-plugins",
         "--no-interaction", "--prefer-dist", "laravel/laravel", app, SKELETON])
    (app / "resources/views/welcome.blade.php").unlink()
    shutil.copytree(HERE / "laravel", app, dirs_exist_ok=True)
    shutil.copy(LOCK, app / "composer.lock")
    run([args.composer, "install", "--no-dev", "--no-plugins", "--no-scripts", "--no-interaction",
         "--prefer-dist", "--classmap-authoritative"], cwd=app)
    shutil.copy(ROOT / "examples/workers/laravel.php", app / "public/worker.php")
    for name, entry in (("fresh", "public/index.php"), ("worker", "public/worker.php")):
        run([args.phpc, "build", "--web", "--trust-laravel", entry, "-o", out / name], cwd=app)
    (out / "laravel").write_text("")
    print(f"Built {out / 'fresh'} and {out / 'worker'}")


def laravel_database(path):
    with sqlite3.connect(path) as db:
        db.executescript("""
            create table users(id integer primary key, name text, email text unique, email_verified_at text,
                password text, remember_token text, created_at text, updated_at text);
            insert into users(id, name, email, password) values (1, 'Alice', 'alice@example.test', 'unused');
            create table sessions(id text primary key, user_id integer, ip_address text,
                user_agent text, payload text, last_activity integer);
        """)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    def __init__(self, exe, state, workers, name, sessions=None):
        self.name = name
        self.port = free_port()
        self.log = state / f"{name}.log"
        self.marker = LARAVEL_BOOT if sessions else BOOT
        for sub in ("cache", "log", "sessions"):
            (state / name / sub).mkdir(parents=True, exist_ok=True)
        env = {
            "PATH": "/usr/bin:/bin", "APP_ENV": "prod", "APP_DEBUG": "0", "APP_SECRET": SECRET,
            "APP_RUNTIME_OPTIONS": '{"disable_dotenv":true}',
            "APP_CACHE_DIR": str(state / name / "cache"), "APP_LOG_DIR": str(state / name / "log"),
            "APP_SESSION_DIR": str(state / name / "sessions"),
        }
        if sessions:
            database = state / name / "app.sqlite"
            laravel_database(database)
            env = {
                "PATH": "/usr/bin:/bin", "APP_KEY": LARAVEL_KEY, "APP_ENV": "production",
                "APP_DEBUG": "false", "APP_URL": "http://fixture.test", "LOG_CHANNEL": "stderr",
                "SESSION_DRIVER": sessions, "CACHE_STORE": "array", "DB_CONNECTION": "sqlite",
                "DB_DATABASE": str(database), "PHPC_STATE_DIR": str(state / name / "laravel"),
            }
        with open(self.log, "wb") as log:
            self.process = subprocess.Popen(
                [exe, "--port", str(self.port), "--workers", str(workers)],
                env=env, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise SystemExit(f"{name} exited: {self.log.read_text()}")
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                return
            except OSError:
                time.sleep(0.1)
        raise SystemExit(f"{name} did not listen")

    @property
    def base(self):
        return f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.process.terminate()
        self.process.wait(timeout=30)

    def boots(self):
        return self.log.read_text(errors="replace").count(self.marker)


def send(base, method, target, headers, body):
    url = urllib.parse.urlsplit(base)
    connection = http.client.HTTPConnection(url.hostname, url.port, timeout=30)
    # A fixed Host keeps generated URLs equal across servers and ports.
    headers = {"Host": "fixture.test", **headers}
    try:
        connection.request(method, target, body=body or None, headers=headers)
        response = connection.getresponse()
        return response.status, response.getheaders(), response.read()
    finally:
        connection.close()


def normalize(status, headers, body, jar, strict):
    lines = [str(status)]
    for name, value in headers:
        lower = name.lower()
        # Keep the session cookie even when the loose comparison drops the header.
        if lower == "set-cookie" and value.startswith("PHPSESSID="):
            jar["Cookie"] = value.split(";", 1)[0]
            value = "PHPSESSID=<id>" + value[value.index(";"):]
        if lower == "date" or (not strict and lower not in ("content-type", "location", "x-echo")):
            continue
        lines.append(f"{lower}: {value}")
    return "\n".join(lines) + "\n\n" + body.decode("utf-8", "replace")


def exchange(base, jar, request, strict):
    method, target, headers, body = request
    headers = dict(headers)
    if target == "/session" and "Cookie" in jar:
        headers["Cookie"] = jar["Cookie"]
    return normalize(*send(base, method, target, headers, body), jar, strict)


def verify(args):
    out = args.out.resolve()
    if (out / "laravel").exists():
        return verify_laravel(args, out)
    with tempfile.TemporaryDirectory(prefix="phpc-workers-") as state:
        state = Path(state)
        fresh = Server(out / "fresh", state, 1, "fresh")
        worker = Server(out / "worker", state, 1, "worker")
        external = [(name, url) for name, url in args.external]
        jars = {name: {} for name in ["fresh", "worker"] + [n for n, _ in external]}
        try:
            for round in range(args.rounds):
                for request in SEQUENCE:
                    expected = exchange(fresh.base, jars["fresh"], request, True)
                    actual = exchange(worker.base, jars["worker"], request, True)
                    if actual != expected:
                        raise SystemExit(f"round {round} {request[:2]} differs:\n{expected}\n---\n{actual}")
                    for name, url in external:
                        loose = normalize_loose(expected)
                        other = normalize_loose(exchange(url, jars[name], request, False))
                        if other != loose:
                            raise SystemExit(f"{name} {request[:2]} differs:\n{loose}\n---\n{other}")
        finally:
            fresh.stop()
            worker.stop()
        total = args.rounds * len(SEQUENCE)
        print(f"{total} requests matched byte for byte, Date excluded and session IDs masked")
        print(f"kernel boots: fresh {fresh.boots()}, worker {worker.boots()}")
        # The entry lists the session.* settings that Symfony's session
        # storage sets, so session requests keep the worker.
        if fresh.boots() != total or worker.boots() != 1:
            raise SystemExit("unexpected kernel boot count")


TOKEN = re.compile(rb'name="_token" value="([^"]+)"')


class Clients:
    """Cookie jars and CSRF tokens of the Laravel clients of one server."""

    def __init__(self, base):
        self.base = base
        self.jars = {}
        self.tokens = {}

    def exchange(self, request):
        client, method, target, headers, body = request
        jar = self.jars.setdefault(client, {}) if client else {}
        headers = dict(headers)
        if jar:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in jar.items())
        body = body.replace(b"{token}", self.tokens.get(client, "").encode())
        status, response_headers, content = send(self.base, method, target, headers, body)
        lines = [str(status)]
        for name, value in response_headers:
            lower = name.lower()
            if lower == "date":
                continue
            if lower == "set-cookie":
                for key, morsel in SimpleCookie(value).items():
                    if morsel["max-age"] and int(morsel["max-age"]) <= 0:
                        jar.pop(key, None)
                    elif client:
                        jar[key] = morsel.value
                # Values are encrypted with a random IV and expiry is a time.
                value = re.sub(r"^([^=]+)=[^;]*", r"\1=<value>", value)
                value = re.sub(r"expires=[^;]+", "expires=<date>", value)
            lines.append(f"{lower}: {value}")
        if client and (match := TOKEN.search(content)):
            self.tokens[client] = match[1].decode()
        content = TOKEN.sub(b'name="_token" value="<token>"', content)
        return "\n".join(lines) + "\n\n" + content.decode("utf-8", "replace")


def verify_laravel(args, out):
    if args.external:
        raise SystemExit("--external supports only the Symfony fixture")
    total = 0
    for sessions in ("database", "file"):
        with tempfile.TemporaryDirectory(prefix="phpc-workers-") as state:
            state = Path(state)
            fresh = Server(out / "fresh", state, 1, "fresh", sessions)
            worker = Server(out / "worker", state, 1, "worker", sessions)
            expected, actual = Clients(fresh.base), Clients(worker.base)
            try:
                for round in range(args.rounds):
                    for request in LARAVEL_SEQUENCE:
                        want = expected.exchange(request)
                        got = actual.exchange(request)
                        if got != want:
                            raise SystemExit(f"{sessions} sessions, round {round} {request[:3]} differs:\n"
                                             f"{want}\n---\n{got}\n{worker.log.read_text()[-3000:]}")
            finally:
                fresh.stop()
                worker.stop()
            count = args.rounds * len(LARAVEL_SEQUENCE)
            total += count
            retired = args.rounds * sum(r[2] in LARAVEL_RETIRES for r in LARAVEL_SEQUENCE)
            print(f"{sessions} sessions: {count} requests matched, application boots: "
                  f"fresh {fresh.boots()}, worker {worker.boots()}")
            if fresh.boots() != count or worker.boots() != 1 + retired:
                raise SystemExit("unexpected application boot count")
    print(f"{total} requests matched byte for byte, Date excluded and cookie values, "
          "cookie expiry times and CSRF tokens masked")


def normalize_loose(strict):
    head, _, body = strict.partition("\n\n")
    lines = head.split("\n")
    # Servers and proxies emit headers in different orders, so compare them sorted.
    keep = [lines[0]] + sorted(l for l in lines[1:] if l.split(":", 1)[0] in ("content-type", "location", "x-echo"))
    return "\n".join(keep) + "\n\n" + body


def client(base, seconds, start, queue, request):
    method, target, headers, body = request
    samples = []
    while time.time() < start:
        time.sleep(0.001)
    errors, examples = {}, {}
    end = time.perf_counter() + seconds
    while (now := time.perf_counter()) < end:
        try:
            status, _, data = send(base, method, target, headers, body)
            reason = None if status == 200 else f"status {status}"
            example = data[:300].decode("utf-8", "replace")
        except (OSError, http.client.HTTPException) as error:
            reason = type(error).__name__
            example = str(error)
        samples.append(-1 if reason else (time.perf_counter() - now) * 1e6)
        if reason:
            errors[reason] = errors.get(reason, 0) + 1
            examples.setdefault(reason, example)
    queue.put((samples, errors, examples))


def load(base, clients, seconds, request):
    queue = mp.Queue()
    start = time.time() + 0.5
    procs = [mp.Process(target=client, args=(base, seconds, start, queue, request))
             for _ in range(clients)]
    for p in procs:
        p.start()
    samples, errors, examples = [], {}, {}
    for _ in procs:
        # A client that never reports has crashed: fail instead of waiting forever.
        part, part_errors, part_examples = queue.get(timeout=seconds + 120)
        samples += part
        for reason, count in part_errors.items():
            errors[reason] = errors.get(reason, 0) + count
            examples.setdefault(reason, part_examples[reason])
    for p in procs:
        p.join()
    return samples, errors, examples


def percentile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def measure(args):
    out = args.out.resolve()
    samples_path = args.samples.resolve()
    if ROOT in samples_path.parents:
        raise SystemExit("keep raw samples outside the repository")
    # Laravel clients send no cookies, so each request starts a file session.
    sessions = "file" if (out / "laravel").exists() else None
    if sessions and args.external:
        raise SystemExit("--external supports only the Symfony fixture")
    request = LARAVEL_LOAD if sessions else LOAD
    results = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "host": platform.platform(),
               "cpus": os.cpu_count(), "load": os.getloadavg(), "seconds": args.seconds,
               "clients_per_worker": args.clients, "runs": []}
    with tempfile.TemporaryDirectory(prefix="phpc-workers-") as state:
        state = Path(state)
        for workers in args.workers:
            targets = [(name, None) for name in ("fresh", "worker")] + list(args.external)
            for name, url in targets:
                # Each request uses a new connection. Let the previous run's
                # TIME_WAIT sockets expire so that no run starts short of ports.
                time.sleep(args.pause)
                server = None if url else Server(out / name, state, workers, f"{name}-{workers}", sessions)
                base = url or server.base
                try:
                    load(base, args.clients * workers, args.warmup, request)
                    samples, errors, examples = load(base, args.clients * workers, args.seconds, request)
                finally:
                    if server:
                        server.stop()
                ok = [s for s in samples if s >= 0]
                run = {"server": name, "workers": workers, "requests": len(samples),
                       "failed": len(samples) - len(ok), "errors": errors, "examples": examples,
                       "samples_us": ok}
                results["runs"].append(run)
                timing = (f"p50={percentile(ok, .5):,.0f}us p95={percentile(ok, .95):,.0f}us "
                          f"max={max(ok):,.0f}us") if ok else "no successful requests"
                print(f"{name:>8} workers={workers:<3} requests={len(samples)} failed={run['failed']} "
                      f"rps={len(ok) / args.seconds:,.0f} {timing}"
                      + (f" errors={errors}" if errors else ""), flush=True)
                for reason, example in examples.items():
                    print(f"         first {reason}: {example!r}", flush=True)
    results["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    samples_path.write_text(json.dumps(results))
    print(f"raw samples: {samples_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("build")
    p.add_argument("out", type=Path, help="new directory for the app and both executables")
    p.add_argument("--phpc", default=shutil.which("phpc") or "phpc")
    p.add_argument("--composer", default=shutil.which("composer") or "composer")
    p.add_argument("--framework", choices=["symfony", "laravel"], default="symfony")
    p.set_defaults(func=build)
    external = dict(action="append", default=[], type=lambda s: tuple(s.split("=", 1)),
                    metavar="NAME=URL", help="already running server for the same app, such as PHP-FPM")
    p = commands.add_parser("verify")
    p.add_argument("out", type=Path)
    p.add_argument("--rounds", type=int, default=25)
    p.add_argument("--external", **external)
    p.set_defaults(func=verify)
    p = commands.add_parser("measure")
    p.add_argument("out", type=Path)
    p.add_argument("--samples", type=Path, required=True, help="private JSON output outside the repository")
    p.add_argument("--workers", type=int, nargs="+", default=[1, 8])
    p.add_argument("--clients", type=int, default=2, help="closed-loop clients per worker")
    p.add_argument("--seconds", type=float, default=10)
    p.add_argument("--warmup", type=float, default=2)
    p.add_argument("--pause", type=float, default=35,
                   help="seconds to wait before each server so closed connections leave TIME_WAIT")
    p.add_argument("--external", **external)
    p.set_defaults(func=measure)
    args = parser.parse_args()
    if getattr(args, "phpc", "").count("/"):
        # Builds run inside the app directory.
        args.phpc = str(Path(args.phpc).resolve())
    args.func(args)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check and time persistent phpc web workers against fresh request lifecycles.

build    installs the pinned Symfony fixture and builds two web executables
         from it: public/index.php (fresh lifecycle) and public/worker.php
         (examples/workers/symfony.php, one boot per worker).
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
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ENTRY = ROOT / "examples/workers/symfony.php"
SECRET = "phpc-worker-fixture-secret"
BOOT = "phpc fixture kernel created"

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


def run(command, **kwargs):
    print("+", " ".join(map(str, command)), flush=True)
    subprocess.run(command, check=True, **kwargs)


def build(args):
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


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    def __init__(self, exe, state, workers, name):
        self.name = name
        self.port = free_port()
        self.log = state / f"{name}.log"
        for sub in ("cache", "log", "sessions"):
            (state / name / sub).mkdir(parents=True, exist_ok=True)
        env = {
            "PATH": "/usr/bin:/bin", "APP_ENV": "prod", "APP_DEBUG": "0", "APP_SECRET": SECRET,
            "APP_RUNTIME_OPTIONS": '{"disable_dotenv":true}',
            "APP_CACHE_DIR": str(state / name / "cache"), "APP_LOG_DIR": str(state / name / "log"),
            "APP_SESSION_DIR": str(state / name / "sessions"),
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
        return self.log.read_text(errors="replace").count(BOOT)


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
        if lower == "date" or (not strict and lower not in ("content-type", "location", "x-echo")):
            continue
        if lower == "set-cookie" and value.startswith("PHPSESSID="):
            jar["Cookie"] = value.split(";", 1)[0]
            value = "PHPSESSID=<id>" + value[value.index(";"):]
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
                        other = exchange(url, jars[name], request, False)
                        if other != loose:
                            raise SystemExit(f"{name} {request[:2]} differs:\n{loose}\n---\n{other}")
        finally:
            fresh.stop()
            worker.stop()
        total = args.rounds * len(SEQUENCE)
        print(f"{total} requests matched byte for byte, Date excluded and session IDs masked")
        print(f"kernel boots: fresh {fresh.boots()}, worker {worker.boots()}")
        # Symfony's session storage changes session.* settings during each
        # session request. The worker cannot restore them, so it ends that
        # lifecycle after the response and boots again for the next request.
        retired = args.rounds * sum(target == "/session" for _, target, _, _ in SEQUENCE)
        if fresh.boots() != total or worker.boots() != 1 + retired:
            raise SystemExit("unexpected kernel boot count")


def normalize_loose(strict):
    head, _, body = strict.partition("\n\n")
    lines = head.split("\n")
    keep = [lines[0]] + [l for l in lines[1:] if l.split(":", 1)[0] in ("content-type", "location", "x-echo")]
    return "\n".join(keep) + "\n\n" + body


def client(base, seconds, start, queue):
    method, target, headers, body = LOAD
    samples = []
    while time.time() < start:
        time.sleep(0.001)
    end = time.perf_counter() + seconds
    while (now := time.perf_counter()) < end:
        status, _, _ = send(base, method, target, headers, body)
        samples.append((time.perf_counter() - now) * 1e6 if status == 200 else -1)
    queue.put(samples)


def load(base, clients, seconds):
    queue = mp.Queue()
    start = time.time() + 0.5
    procs = [mp.Process(target=client, args=(base, seconds, start, queue)) for _ in range(clients)]
    for p in procs:
        p.start()
    samples = [s for _ in procs for s in queue.get()]
    for p in procs:
        p.join()
    return samples


def percentile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def measure(args):
    out = args.out.resolve()
    samples_path = args.samples.resolve()
    if ROOT in samples_path.parents:
        raise SystemExit("keep raw samples outside the repository")
    results = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "host": platform.platform(),
               "cpus": os.cpu_count(), "load": os.getloadavg(), "seconds": args.seconds,
               "clients_per_worker": args.clients, "runs": []}
    with tempfile.TemporaryDirectory(prefix="phpc-workers-") as state:
        state = Path(state)
        for workers in args.workers:
            targets = [(name, None) for name in ("fresh", "worker")] + list(args.external)
            for name, url in targets:
                server = None if url else Server(out / name, state, workers, f"{name}-{workers}")
                base = url or server.base
                try:
                    load(base, args.clients * workers, args.warmup)
                    samples = load(base, args.clients * workers, args.seconds)
                finally:
                    if server:
                        server.stop()
                ok = [s for s in samples if s >= 0]
                run = {"server": name, "workers": workers, "requests": len(samples),
                       "failed": len(samples) - len(ok), "samples_us": ok}
                results["runs"].append(run)
                print(f"{name:>8} workers={workers:<3} requests={len(samples)} failed={run['failed']} "
                      f"rps={len(ok) / args.seconds:,.0f} p50={percentile(ok, .5):,.0f}us "
                      f"p95={percentile(ok, .95):,.0f}us max={max(ok):,.0f}us", flush=True)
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
    p.add_argument("--external", **external)
    p.set_defaults(func=measure)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

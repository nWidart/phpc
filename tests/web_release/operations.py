"""Run only against a fresh local image pair. All failure routes are test-only."""
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.client import HTTPResponse, IncompleteRead
import json
from pathlib import Path
import select
import shutil
import socket
import subprocess
import sys
import tempfile
from time import monotonic
import uuid

from application import HERE, fixture
from journey import multipart, request, returning, submit

if not __debug__:
    raise SystemExit("unset PYTHONOPTIMIZE for deployment checks")

LIMITS = ["--cpus=1", "--memory=192m", "--memory-swap=192m", "--pids-limit=32",
          "--read-only", "--tmpfs=/tmp:mode=1777,size=32m", "--cap-drop=ALL",
          "--security-opt=no-new-privileges"]
NGINX = "nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10"
# Simulate a TLS terminator. Echo the actual front-side address independently.
PROXY = """
pid /tmp/nginx.pid;
events {}
http {
    access_log off;
    client_body_temp_path /tmp/body;
    proxy_temp_path /tmp/proxy;
    fastcgi_temp_path /tmp/fastcgi;
    uwsgi_temp_path /tmp/uwsgi;
    scgi_temp_path /tmp/scgi;
    server {
        listen 8080;
        resolver 127.0.0.11;
        location / {
            set $backend app;
            proxy_pass http://$backend:8080;
            proxy_http_version 1.1;
            proxy_set_header X-Forwarded-Host inbox.example:8443;
            proxy_set_header X-Forwarded-For $remote_addr;
            proxy_set_header X-Forwarded-Proto https;
            add_header X-Front-Address $remote_addr;
        }
    }
}
"""


def docker(*args, timeout=30):
    return subprocess.check_output(["docker", *args], text=True, timeout=timeout).strip()


def cleanup(*args):
    subprocess.run(["docker", *args], check=True, stdout=subprocess.DEVNULL, timeout=30)


def port(container):
    return int(docker("port", container, "8080/tcp").split(":")[-1])


def build(root, image, builder, runtime):
    app, entry = fixture(root, "composer")
    shutil.copy(HERE / "operations.php", entry)
    template = docker("run", "--rm", *LIMITS, "--network=none", "-w", "/tmp", builder,
                      "sh", "-ec", "phpc init --docker --local >/dev/null; cat Dockerfile")
    (app / "Dockerfile").write_text(template.replace("phpc-builder:local", builder)
                                  .replace("phpc-runtime:local", runtime))
    docker("build", "--provenance=false", "-t", image, app, timeout=300)


def forwarding(direct, proxy):
    forged = {"Host": "direct.example", "X-Forwarded-Host": "wrong.example",
              "X-Forwarded-For": "192.0.2.7", "X-Forwarded-Proto": "https",
              "Forwarded": "for=192.0.2.7", "X_Forwarded_For": "192.0.2.8",
              "X-Real-IP": "192.0.2.9"}
    baseline = json.loads(request(direct, "/identity", {}, extra={"Host": "direct.example"})[1])
    plain = json.loads(request(direct, "/identity", {}, extra=forged)[1])
    assert plain[:5] == ["direct.example", "direct.example", "8080", "http", None], plain
    assert plain == baseline and plain[5] and plain[5] not in forged.values() and plain[6] == [], plain
    headers, body = request(proxy, "/identity", {}, extra=forged)
    assert json.loads(body) == ["inbox.example:8443", "inbox.example", "8443", "https",
                                "on", headers["X-Front-Address"], []], body


def clean_request(port):
    headers, body = request(port, "/clean", {})
    assert "X-Mark" not in headers and "Set-Cookie" not in headers, headers
    assert json.loads(body) == [None, None, None, None, [], [], [], None], body
    return headers["X-Worker"]


def users(port, threads):
    clients = {"Alice": {}, "Bob": {}}

    def login(user):
        jar = clients[user]
        request(port, "/result", jar, 401)
        old = jar.copy()
        auth = b64encode(f"{user}:test-{user}".encode()).decode()
        headers, token = request(port, "/login", jar, extra={
            "Authorization": "Basic " + auth, "X-Mark": user})
        assert headers["X-Mark"] == user and token and jar != old
        request(port, "/result", old, 401)
        return token.decode(), headers["X-Worker"]

    (alice, first), (bob, second) = threads.map(login, clients)
    assert alice != bob and first != second
    failed, _ = request(port, "/login", {}, 401, extra={
        "Authorization": "Basic QWxpY2U6YmFk", "X-Mark": "failed"})
    assert clean_request(port) == failed["X-Worker"]
    submit(port, clients["Bob"], alice, "Bob", 419)
    assert json.loads(request(port, "/result", clients["Bob"])[1])["file"] is None
    list(threads.map(lambda u, t: submit(port, clients[u], t, u, 302), clients, [alice, bob]))
    returning(port, clients)
    clean_request(port)
    return clients, alice, bob


class Site:
    def __init__(self, name):
        self.name = name

    def shell(self, command):
        return docker("exec", self.name, "sh", "-ec", 'cd "$PHPC_STATE_DIR"; ' + command)

    def ready(self):
        self.shell("for i in $(seq 100); do /app/site healthcheck 2>/dev/null && exit 0; "
                   "sleep .05; done; /app/site healthcheck")
        self.port = port(self.name)

    def workers(self):
        return set(self.shell("cat /proc/1/task/1/children").split())

    def wait(self, pattern):
        self.shell(f'for i in $(seq 150); do test -s {pattern} && exit 0; sleep .01; done; exit 1')

    def check_uploads(self):
        self.shell('test "$(find /tmp -name "phpc-uploads-*" -type d | wc -l)" = 2; '
                   'test -z "$(find /tmp -type f)"')

    def restart(self):
        docker("restart", self.name)
        self.ready()

    def saturation(self, threads, clients):
        first = clean_request(self.port)
        a = threads.submit(request, self.port, "/hold", {})
        self.wait("hold-*")
        second = clean_request(self.port)
        assert first != second
        returning(self.port, clients)
        b = threads.submit(request, self.port, "/drain", {})
        self.wait("drain-*")
        self.shell("/app/site healthcheck")
        # No worker free. Exactly one request waits, the excess is rejected
        # while the waiter is still pending, then the waiter expires.
        with self.send(b"GET /queued HTTP/1.1\r\nHost: local\r\n\r\n") as queued:
            assert not select.select([queued], [], [], .08)[0], "queue slot missing"
            request(self.port, "/queued", {}, 503)
            assert not select.select([queued], [], [], 0)[0], "excess request waited too"
            assert self.status(queued) == 503
        self.shell("test ! -e dispatched; touch release")
        for future in [a, b]:
            assert future.result()[1] == b"finished"
        self.shell("rm release drain-* hold-*")

    def send(self, data):
        conn = socket.create_connection(("127.0.0.1", self.port), timeout=7)
        conn.sendall(data)
        return conn

    @staticmethod
    def status(conn):
        with HTTPResponse(conn) as response:
            response.begin()
            return response.status

    def transport(self):
        for fields, status in [(b"Host: other", 400), (b"Content-Length: 8388609", 413),
                               (b"Content-Length: 0\r\nTransfer-Encoding: chunked", 400)]:
            with self.send(b"POST /queued HTTP/1.1\r\nHost: local\r\n" + fields + b"\r\n\r\n") as conn:
                assert self.status(conn) == status
        self.shell("test ! -e dispatched")
        with self.send(b"POST /queued HTTP/1.1\r\nHost: local\r\nContent-Length: 9\r\n\r\na") as conn:
            assert self.status(conn) == 504
        self.ready()
        self.shell("test ! -e dispatched")
        headers, body = request(self.port, "/stream", {})
        assert headers["Transfer-Encoding"] == "chunked" and body == b"abcdefgh" * (1 << 19)
        with self.send(b"GET /blocked HTTP/1.1\r\nHost: local\r\n\r\n") as conn:
            with HTTPResponse(conn) as response:
                response.begin()
                assert response.read(8) == b"abcdefgh"
                pid = response.headers["X-Worker"]
                assert pid != clean_request(self.port)
                self.shell("test ! -e finished")
        self.wait_gone(pid)
        self.shell("test ! -e finished")

    def wait_gone(self, pid):
        assert pid.isdecimal() and int(pid) > 1
        self.shell(f"for i in $(seq 120); do test ! -e /proc/{pid} && exit 0; sleep .05; done; exit 1")
        self.ready()
        assert len(self.workers()) == 2 and pid not in self.workers()

    def failures(self, threads):
        request(self.port, "/memory", {}, 500)
        clean_request(self.port)
        write = threads.submit(request, self.port, "/write", {}, 502, b"write",
                               {"Content-Type": "text/plain"})
        self.wait("writes")
        pid = self.shell("cat writes")
        assert pid.isdecimal() and int(pid) > 1 and pid in self.workers()
        # Check inside the container before the supervisor's restart delay ends.
        self.shell(f"kill -KILL {pid}; for i in $(seq 20); do "
                   "if ! /app/site healthcheck 2>/dev/null; then exit 0; fi; sleep .005; done; exit 1")
        write.result()
        self.wait_gone(pid)
        clean_request(self.port)
        assert self.shell("cat writes") == pid

        # Once the response starts, the only honest failure is a truncated stream.
        with self.send(b"POST /partial HTTP/1.1\r\nHost: local\r\nContent-Length: 0\r\n\r\n") as conn:
            with HTTPResponse(conn) as response:
                response.begin()
                assert response.status == 200 and response.read(7) == b"started"
                pid = response.headers["X-Worker"]
                assert pid.isdecimal() and int(pid) > 1 and pid in self.workers()
                self.shell(f"kill -KILL {pid}")
                try:
                    response.read()
                    raise AssertionError("truncated stream reported success")
                except IncompleteRead:
                    pass
        self.wait_gone(pid)
        assert self.shell("cat partials") == pid

        pending = threads.submit(request, self.port, "/cancel", {}, 504, multipart("x", "Alice"))
        self.wait("cancel-*")
        self.shell('file=$(cat cancel-*); test -s "$file"; test -d "${file%/*}"; '
                   'case "$file" in /tmp/phpc-uploads-*/*) ;; *) exit 1;; esac')
        pending.result()
        self.ready()
        self.shell('test ! -e "$(cat cancel-*)"')
        self.check_uploads()

    def sustained(self, threads):
        def work(i):
            data = bytes([i % 256]) * (256 * 1024)
            headers, body = request(self.port, "/work", {}, data=data,
                                    extra={"Content-Type": "application/octet-stream"})
            assert int(body) == len(data)
            return headers["X-Worker"]

        self.shell('cd /sys/fs/cgroup; test "$(cat memory.max)" = 201326592; '
                   'set -- $(cat cpu.max); test "$1" = "$2"')
        initial = self.workers()
        samples = []
        seen = set()
        for _ in range(6):
            seen.update(threads.map(work, range(80)))
            self.ready()
            samples.append(int(self.shell("awk '$1 == \"anon\" {print $2}' /sys/fs/cgroup/memory.stat")))
        print("Anonymous bytes after each 80 requests:", samples)
        assert min(samples) > 0 and max(samples) - min(samples) < 32 << 20
        self.shell("grep -qx 'oom_kill 0' /sys/fs/cgroup/memory.events")
        assert seen.issuperset(initial) and initial.isdisjoint(self.workers()), seen
        clean_request(self.port)
        self.check_uploads()

    def shutdown(self, threads):
        drain = threads.submit(request, self.port, "/drain", {})
        self.wait("drain-*")
        # Observe readiness disappearing while PID 1 is still draining.
        self.shell("kill -TERM 1; for i in $(seq 50); do "
                   "if ! /app/site healthcheck 2>/dev/null; then touch release; exit 0; fi; "
                   "sleep .01; done; exit 1")
        assert drain.result()[1] == b"finished"
        assert docker("wait", self.name, timeout=6) == "0"
        docker("start", self.name)
        self.ready()
        self.shell("rm release")
        with self.send(b"GET /hold HTTP/1.1\r\nHost: local\r\n\r\n") as active:
            self.wait("hold-*")
            start = monotonic()
            docker("stop", "--timeout=6", self.name, timeout=9)
            assert monotonic() - start < 6 and docker("wait", self.name) == "0"
            assert active.recv(1) == b""
        logs = subprocess.check_output(["docker", "logs", self.name], text=True,
                                       stderr=subprocess.STDOUT, timeout=10)
        assert "shutdown deadline expired" in logs
        assert "Allowed memory size of 16777216 bytes exhausted" in logs


def check(builder, runtime):
    name = "phpc-ops-" + uuid.uuid4().hex[:12]
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        build(root, name, builder, runtime)
        stack.callback(cleanup, "image", "rm", name)
        docker("network", "create", name)
        stack.callback(cleanup, "network", "rm", name)
        volume = docker("volume", "create", name)
        stack.callback(cleanup, "volume", "rm", volume)
        run = ["run", "-d", *LIMITS, "--network", name, "-p", "127.0.0.1::8080"]
        proxy = docker(*run, "--name", name + "-proxy", "--user=10001:10001", "--entrypoint=sh",
                       NGINX, "-ec", "cat >/tmp/nginx.conf <<'EOF'\n" + PROXY +
                       "EOF\nexec nginx -c /tmp/nginx.conf -g 'daemon off;'", timeout=120)
        stack.callback(cleanup, "rm", "-f", proxy)
        ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", proxy)
        site = Site(docker(*run, "--name", name, "--network-alias=app", "-v", volume + ":/var/lib/phpc",
                           name, "--trusted-proxy", ip, "--workers", "2", "--queue", "1",
                           "--queue-timeout-ms", "800", "--timeout-ms", "4500",
                           "--drain-timeout-ms", "1800", "--max-requests", "100"))
        stack.callback(cleanup, "rm", "-f", site.name)
        threads = stack.enter_context(ThreadPoolExecutor(max_workers=2))
        try:
            site.ready()
            forwarding(site.port, port(proxy))
            clients, alice, bob = users(site.port, threads)
            site.check_uploads()
            site.saturation(threads, clients)
            site.restart()
            returning(site.port, clients)
            request(site.port, "/logout", clients["Alice"], 419, multipart(bob, "Alice"))
            revoked = clients["Alice"].copy()
            request(site.port, "/logout", clients["Alice"], 200, multipart(alice, "Alice"))
            request(site.port, "/result", revoked.copy(), 401)
            print("Passed proxy, users, restart and overload")
            site.transport()
            site.failures(threads)
            print("Passed transport, worker recovery and upload cleanup")
            site.restart()
            site.sustained(threads)
            request(site.port, "/result", revoked.copy(), 401)
            returning(site.port, {"Bob": clients["Bob"]})
            site.shutdown(threads)
            print("Passed recycling, memory and shutdown")
        except Exception:
            for container in [site.name, proxy]:
                subprocess.run(["docker", "logs", "--tail=30", container])
            raise


if __name__ == "__main__":
    check(*sys.argv[1:])

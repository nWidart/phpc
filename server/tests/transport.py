"""Build the static library, link a C host, and drive it over loopback TCP."""
import http.client
import json
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "tests/worker.py"
GET = b"GET / HTTP/1.1\r\nHost: example.org\r\n\r\n"


def wait_for(predicate, seconds=3):
    deadline = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError(f"condition not met within {seconds}s")
        time.sleep(.01)


def gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = subprocess.check_output(
            ["cargo", "build", "--locked", "--message-format=json"], cwd=ROOT
        )
        archive, = [name for line in build.splitlines()
                    for name in json.loads(line).get("filenames", [])
                    if name.endswith("/libphpc_server_v1.a")]
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.binary = Path(tmp.name) / "server"
        libs = ["-liconv"] if sys.platform == "darwin" else ["-ldl", "-lrt", "-lutil"]
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Iinclude",
                        "-I../src/embedded/web", "-Itests", *cls.sources, archive, *libs, "-lpthread", "-lm",
                        "-o", cls.binary], cwd=ROOT, check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "events"

    def events(self):
        return self.log.read_text().splitlines()

    def workers(self):
        return [int(line.split()[0]) for line in self.events() if line.endswith(" boot")]

    def connect(self):
        return socket.create_connection(self.address, timeout=8)

    def exchange(self, raw, method="GET"):
        with self.connect() as client:
            client.sendall(raw)
            with http.client.HTTPResponse(client, method=method) as response:
                response.begin()
                return response.status, response.headers, response.read()

    def get(self, path="/", method="GET"):
        return self.exchange(f"{method} {path} HTTP/1.1\r\nHost: test\r\n\r\n".encode(), method)


class Transport(ServerTest):
    sources = ["tests/consumer.c"]

    def start(self, *, address="", port=0, timeout=5000, request=0, response=0,
              worker=WORKER, startup="", error=None):
        args = [self.binary, worker, address, str(port), str(timeout),
                str(request), str(response)]
        env = dict(os.environ, EVENTS=str(self.log), STARTUP=startup)
        if error:
            result = subprocess.run(args, env=env, capture_output=True, timeout=8)
            self.assertEqual(result.returncode, 1, result)
            self.assertIn(error, result.stderr)
            self.assertFalse(result.stdout)
            return
        self.proc = subprocess.Popen(args, env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.stop)
        self.assertTrue(select.select([self.proc.stdout], [], [], 8)[0], "no startup result")
        self.port = int(self.proc.stdout.readline())
        self.assertTrue(0 < self.port <= 65535)
        self.address = (address or "127.0.0.1", self.port)

    def stop(self):
        if self.proc is None:
            return
        proc, self.proc = self.proc, None
        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        self.assertEqual(proc.returncode, 0, (out, err))
        for pid in self.workers():
            self.assertTrue(gone(pid), f"worker {pid} still exists")
        return out, err

    def test_startup_and_reservation(self):
        self.start(address="localhost", error=b"numeric IP")
        self.start(worker="/no/such/worker", error=b"start worker")
        self.start(startup="invalid", error=b"invalid worker message")
        self.start(startup="hang", timeout=750, error=b"timed out")
        for pid in self.workers():
            self.assertTrue(gone(pid))
        self.start()
        self.start(address="127.0.0.1", port=self.port, error=b"bind")
        port = self.port
        self.stop()
        self.start(address="127.0.0.1", port=port)
        self.assertEqual(self.port, port)
        self.assertEqual(self.get()[2], b"ok")

    def test_explicit_ipv6_loopback(self):
        try:
            with socket.socket(socket.AF_INET6) as probe:
                probe.bind(("::1", 0))
        except OSError as error:
            self.skipTest(f"IPv6 loopback unavailable: {error}")
        self.start(address="::1")
        info = json.loads(self.get("/meta")[2])
        self.assertEqual(info["local"], ["::1", self.port])
        self.assertEqual(info["peer"][0], "::1")

    def test_exact_metadata_and_interleaved_fields(self):
        self.start()
        target = "/meta/a%2Fb?x=1&x=2&v[]=+%23?"
        pairs = [["Host", "[::1]:8080"], ["X-Dup", "a"], ["X-Other", "b"], ["X-Dup", "c"]]
        with self.connect() as client:
            peer = list(client.getsockname())
            raw = f"PATCH {target} HTTP/1.1\r\n"
            raw += "".join(f"{k}: {v}\r\n" for k, v in pairs) + "\r\n"
            for byte in raw.encode():
                client.sendall(bytes([byte]))
            with http.client.HTTPResponse(client) as response:
                response.begin()
                self.assertEqual(json.loads(response.read()), dict(
                    method="PATCH", target=target, version="HTTP/1.1", scheme="http",
                    local=list(self.address), peer=peer, headers=pairs))

    def test_stream_upload_and_response(self):
        self.start()
        body = bytes(range(256)) * 1025
        with self.connect() as client:
            client.sendall(f"POST / HTTP/1.1\r\nHost: test\r\nContent-Length: {len(body)}\r\n\r\n".encode())
            client.sendall(body[:100])
            wait_for(lambda: self.events()[-1].endswith(" receiving"))
            client.sendall(body[100:])
            with http.client.HTTPResponse(client) as response:
                response.begin()
                self.assertEqual(response.read(), body)
        with self.connect() as client:
            client.sendall(GET.replace(b"/ ", b"/stream "))
            with http.client.HTTPResponse(client) as response:
                response.begin()
                self.assertEqual(response.read(5), b"first")
                Path(str(self.log) + ".release").touch()
                self.assertEqual(response.read(), b"last")
        self.assertEqual(self.get("/split")[2], b"ok")
        self.assertEqual(len(self.workers()), 1)

    def test_head_cookies_empty_statuses_and_diagnostics(self):
        self.start()
        with self.connect() as client:
            client.sendall(GET.replace(b"GET", b"HEAD"))
            with client.makefile("rb") as stream:
                head, body = stream.read().split(b"\r\n\r\n", 1)
            self.assertIn(b"content-length: 2", head.lower())
            self.assertEqual(body, b"")
        # No representation length was supplied. HEAD cannot claim zero.
        self.assertIsNone(self.get("/cookies", "HEAD")[1]["Content-Length"])
        status, headers, body = self.get("/cookies")
        self.assertEqual((status, headers["location"], body), (302, "/home", b"redirect"))
        self.assertEqual(headers.get_all("set-cookie"), ["a=1", "b=2; HttpOnly"])
        for code in (204, 205, 304):
            status, _, body = self.get(f"/{code}")
            self.assertEqual((status, body), (code, b""))
        self.assertEqual(self.get("/stdout")[2], b"clean")
        self.assertEqual(len(self.workers()), 1)
        self.assertEqual(self.stop(), (b"worker stdout\n", b"worker stderr\n"))

    def test_invalid_requests_never_dispatched(self):
        self.start()
        for target in ["http://test/path", "/bad#frag", "/%00", "/%", "/%a", "/%0g", "/back\\slash"]:
            with self.subTest(target=target):
                self.assertEqual(self.get(target)[0], 400)
        for fields in ["", "Host: x\r\nHost: y", "Host: user@host", "Host: x:65536",
                       "Host: [::1", "Host: x\r\nTrailer: Foo"]:
            with self.subTest(fields=fields):
                self.assertEqual(self.exchange(f"GET / HTTP/1.1\r\n{fields}\r\n\r\n".encode())[0], 400)
        length = "Content-Length: 0"
        chunked = "Transfer-Encoding: chunked"
        for fields in [(length, chunked), (chunked, length), (length, length),
                       (length, "Content-Length: 1"), (chunked, chunked),
                       ("Transfer-Encoding: gzip, chunked",), ("Content-Length: +0",)]:
            with self.subTest(fields=fields):
                raw = "POST / HTTP/1.1\r\nHost: test\r\n" + "\r\n".join(fields) + "\r\n\r\n"
                self.assertEqual(self.exchange(raw.encode())[0], 400)
        self.assertEqual(self.exchange(GET.replace(b"1.1", b"1.0"))[0], 505)
        for fields in [b"X: y\r\n" * 100, b"X: " + b"a" * 32768 + b"\r\n"]:
            self.assertEqual(self.exchange(GET[:-2] + fields + b"\r\n")[0], 431)
        self.assertEqual(len(self.events()), 1)

    def test_request_limits_and_chunk_decoding(self):
        self.start(request=4)
        head = b"POST / HTTP/1.1\r\nHost: test\r\n"
        self.assertEqual(self.exchange(head + b"Content-Length: 5\r\n\r\n")[0], 413)
        self.assertEqual(len(self.events()), 1)
        chunked = head + b"Transfer-Encoding: chunked\r\n\r\n"
        self.assertEqual(self.exchange(chunked + b"2\r\na\0\r\n2\r\nbc\r\n0\r\n\r\n")[2], b"a\0bc")
        self.assertEqual(self.exchange(chunked + b"2\r\nab\r\n3\r\ncde\r\n0\r\n\r\n")[0], 413)
        self.assertTrue(gone(self.workers()[0]))
        self.assertEqual(self.get()[2], b"ok")
        self.assertEqual(len(self.workers()), 2)

    def test_response_limits_and_required_completion(self):
        self.start(response=4)
        raw = b"POST / HTTP/1.1\r\nHost: test\r\nContent-Length: "
        self.assertEqual(self.exchange(raw + b"4\r\n\r\nabcd")[2], b"abcd")
        self.assertEqual(self.exchange(raw + b"5\r\n\r\nabcde")[0], 502)
        self.assertEqual(self.get("/undeclared", "HEAD")[0], 502)
        self.assertEqual(self.get("/bad-end", "HEAD")[0], 502)
        for path in ["/undeclared", "/wrong-length", "/missing-end"]:
            with self.subTest(path=path):
                with self.assertRaises((http.client.IncompleteRead, http.client.RemoteDisconnected,
                                        ConnectionResetError)):
                    self.get(path)
                self.assertEqual(self.get()[2], b"ok")

    def test_discard_unsolicited_data_before_dispatch(self):
        self.start()
        self.assertEqual(self.get("/unsolicited")[0], 200)
        self.assertEqual(self.get()[2], b"ok")
        self.assertEqual(len(self.workers()), 2)
        self.assertTrue(gone(self.workers()[0]))

    def test_worker_failure_is_never_replayed(self):
        self.start()
        for path in ["/crash", "/partial", "/bad-id", "/bad-version", "/bad-order", "/oversize"]:
            with self.subTest(path=path):
                old = self.workers()[-1]
                self.assertEqual(self.get(path, "POST")[0], 502)
                self.assertTrue(gone(old))
                self.assertEqual(self.get()[2], b"ok")
                self.assertEqual(sum(" start " in e and e.endswith(" " + path)
                                     for e in self.events()), 1)

    def test_incomplete_headers_time_out_before_dispatch(self):
        self.start(timeout=1000)
        with self.connect() as client:
            client.sendall(b"GET / HTTP/1.1\r\nHost: x")
            client.settimeout(3)
            self.assertEqual(client.recv(1), b"")
        self.assertEqual(len(self.events()), 1)
        self.assertEqual(self.get()[2], b"ok")

    def test_worker_and_upload_deadlines(self):
        self.start(timeout=1000)
        self.assertEqual(self.get("/hang")[0], 504)
        self.assertTrue(gone(self.workers()[0]))
        with self.connect() as client:
            client.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\n\r\na")
            with http.client.HTTPResponse(client) as response:
                response.begin()
                self.assertEqual(response.status, 504)
        self.assertTrue(gone(self.workers()[-1]))
        self.assertEqual(self.get()[2], b"ok")

    def test_worker_death_during_stalled_upload(self):
        self.start(timeout=20000)
        with self.connect() as client:
            client.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\n\r\na")
            wait_for(lambda: self.events()[-1].endswith(" receiving"))
            os.kill(self.workers()[0], signal.SIGKILL)
            client.settimeout(3)
            with http.client.HTTPResponse(client) as response:
                response.begin()
                self.assertEqual(response.status, 502)
        self.assertEqual(self.get("/after")[2], b"ok")
        self.assertEqual(len(self.workers()), 2)

    def test_deadline_while_writing_to_worker(self):
        self.start(timeout=1500, request=32 << 20)
        with self.connect() as client:
            client.sendall(b"POST /no-read HTTP/1.1\r\nHost: x\r\nContent-Length: 33554432\r\n\r\n")
            wait_for(lambda: self.events()[-1].endswith(" /no-read"))
            client.settimeout(.5)
            with self.assertRaises(socket.timeout):
                client.sendall(b"x" * (32 << 20))
            wait_for(lambda: gone(self.workers()[0]))
        self.assertEqual(self.get()[2], b"ok")

    def test_deadline_while_streaming_from_worker(self):
        self.start(timeout=1000)
        with self.connect() as client:
            client.sendall(GET.replace(b"/ ", b"/stream "))
            with http.client.HTTPResponse(client) as response:
                response.begin()
                self.assertEqual(response.read(5), b"first")
                with self.assertRaises(http.client.IncompleteRead):
                    response.read()
        self.assertTrue(gone(self.workers()[0]))
        self.assertEqual(self.get()[2], b"ok")

    def test_disconnect_and_stop_cancel_active_workers(self):
        self.start(timeout=20000)
        for raw in [b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 5\r\n\r\na",
                    GET.replace(b"/ ", b"/hang ")]:
            count = len(self.events())
            with self.connect() as client:
                client.sendall(raw)
                wait_for(lambda: any(" receiving" in e or " /hang" in e
                                     for e in self.events()[count:]))
                pid = self.workers()[-1]
            wait_for(lambda: gone(pid))
        with self.connect() as client:
            client.sendall(GET.replace(b"/ ", b"/hang "))
            wait_for(lambda: len(self.workers()) == 3 and self.events()[-1].endswith(" /hang"))
            self.stop()

    def test_backpressure_and_busy_admission(self):
        self.start(timeout=20000)
        with self.connect() as client:
            client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            client.sendall(GET.replace(b"/ ", b"/large "))
            with http.client.HTTPResponse(client) as response:
                response.begin()
                self.assertEqual(response.status, 200)
                wait_for(lambda: self.events()[-1].endswith((" blocked", " drained")))
                self.assertTrue(self.events()[-1].endswith(" blocked"))
                self.assertEqual(self.get()[0], 503)
        wait_for(lambda: gone(self.workers()[0]))
        self.assertEqual(self.get()[2], b"ok")


class Supervisor(ServerTest):
    sources = ["../src/embedded/web/site.c", "tests/site.c"]

    def start(self, *args, **env):
        self.proc = subprocess.Popen([self.binary, "--port", "0", *args], cwd=self.log.parent,
                                     env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     start_new_session=True)
        self.addCleanup(self.stop)
        self.assertTrue(select.select([self.proc.stdout], [], [], 5)[0])
        line = self.proc.stdout.readline()
        self.assertTrue(line.startswith(b"Listening on http://127.0.0.1:"), line)
        self.port = int(line.rsplit(b":", 1)[1])
        self.address = ("127.0.0.1", self.port)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        try:
            out, err = self.proc.communicate(timeout=7)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.communicate()
            raise
        self.assertEqual(self.proc.returncode, 0, (out, err))
        for pid in self.workers():
            self.assertTrue(gone(pid), f"worker {pid} still exists")

    def ready(self):
        result = subprocess.run([self.binary, "healthcheck"], cwd=self.log.parent,
                                env={"PORT": str(self.port)}, capture_output=True, timeout=4)
        return result.returncode == 0

    def send(self, path):
        client = self.connect()
        self.addCleanup(client.close)
        client.sendall(GET.replace(b"/ ", path.encode() + b" "))
        return client

    def read(self, client):
        with http.client.HTTPResponse(client) as response:
            response.begin()
            return response.status, response.read()

    def hold(self):
        before = len(self.events())
        client = self.send("/hold")
        wait_for(lambda: any(e.endswith(" /hold") for e in self.events()[before:]))
        return client

    def touch(self, name):
        path = self.log.with_name(name)
        path.touch()
        return path

    def test_settings_and_private_probe(self):
        for args, env, message in [
            ([], {"PHPC_WORKERS": "0"}, b"PHPC_WORKERS"),
            (["--workers", "65"], {}, b"--workers"),
            (["--workers", "1", "--workers", "2"], {}, b"duplicate"),
            (["--trusted-proxy", "*"], {}, b"--trusted-proxy"),
            (["--max-requests", "0"], {}, b"--max-requests"),
            (["--queue", "1025"], {}, b"--queue"),
            (["--timeout-ms", "0"], {}, b"--timeout-ms"),
            (["--queue-timeout-ms", "-1"], {}, b"--queue-timeout-ms"),
            (["--drain-timeout-ms"], {}, b"--drain-timeout-ms"),
            ([], {"PORT": "bad"}, b"PORT"),
            ([], {"PHPC_HOST": "hostname"}, b"PHPC_HOST"),
        ]:
            with self.subTest(args=args, env=env):
                result = subprocess.run([self.binary, *args], cwd=self.log.parent, env=env,
                                        capture_output=True, timeout=4)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertFalse(result.stdout)
        self.start("--host", "127.0.0.1", "--workers", "1", PHPC_HOST="bad",
                   PORT="bad", PHPC_WORKERS="bad")
        self.assertTrue(self.ready())
        self.assertEqual(len(self.events()), 1)
        self.assertEqual(self.get("/healthcheck")[2], b"/healthcheck")
        self.proc.terminate()
        self.assertEqual(self.proc.wait(3), 0)
        self.assertFalse(self.ready())

    def test_planned_recycle_after_complete_responses(self):
        self.start("--workers", "1", "--max-requests", "2")
        first, = self.workers()
        self.assertEqual(self.get("/one")[2], b"/one")
        self.assertEqual(self.workers(), [first])
        self.assertEqual(self.get("/two")[2], b"/two")
        self.assertTrue(gone(first))
        self.assertEqual(self.get("/three")[2], b"/three")
        self.assertEqual(len(self.workers()), 2)

    def test_trusted_proxy_requires_one_complete_hop(self):
        self.start("--trusted-proxy", "127.0.0.1")
        fields = [b"X-Forwarded-Host: [::1]", b"X-Forwarded-Proto: https",
                  b"X-Forwarded-For: 2001:db8::1"]

        def status(headers):
            raw = b"GET / HTTP/1.1\r\nHost: local\r\n" + b"\r\n".join(headers) + b"\r\n\r\n"
            return self.exchange(raw)[0]

        for index, suffix in enumerate([b":bad", b",http", b", 192.0.2.1"]):
            self.assertEqual(status(fields[:index] + fields[index+1:]), 400)
            self.assertEqual(status(fields + [fields[index]]), 400)
            invalid = fields.copy()
            invalid[index] += suffix
            self.assertEqual(status(invalid), 400)
        self.assertEqual(len(self.events()), 2)  # Only worker startup.
        self.assertEqual(status(fields), 200)

    def test_concurrent_fast_and_slow(self):
        self.start("--queue", "0", PHPC_WORKERS="2")
        slow = self.hold()
        self.assertEqual(self.get("/fast")[2], b"/fast")
        self.assertEqual(len(set(e.split()[0] for e in self.events() if " /" in e)), 2)
        second = self.hold()
        self.assertTrue(self.ready())
        self.assertEqual(self.get("/excess")[0], 503)
        self.assertEqual(self.get("/test.css")[2], b"body{}")
        self.assertEqual(self.get("/test.css", "HEAD")[1]["Content-Length"], "6")
        self.assertEqual(self.get("/test.css", "POST")[0], 503)
        self.assertFalse(any("/test.css" in e for e in self.events()))
        self.touch("release")
        for client in (slow, second):
            self.assertEqual(self.read(client), (200, b"/hold"))
        self.assertFalse(any("/excess" in e for e in self.events()))
        self.assertEqual(len(self.workers()), 2)

    def test_queue_cancellation_and_saturation(self):
        self.start("--workers", "1", "--queue", "1")
        active = self.hold()
        cancelled = self.send("/cancelled")
        rejected = self.send("/excess")
        self.assertEqual(self.read(rejected)[0], 503)
        cancelled.shutdown(socket.SHUT_WR)
        self.assertEqual(cancelled.recv(1), b"")
        # A new request can take the cancelled waiter's place before the
        # active exchange ends. An additional request is still rejected.
        queued = self.send("/queued")
        self.assertEqual(self.get("/excess")[0], 503)
        self.touch("release")
        self.assertEqual(self.read(active), (200, b"/hold"))
        self.assertEqual(self.read(queued), (200, b"/queued"))
        self.assertEqual([e.split()[1] for e in self.events()], ["boot", "/hold", "/queued"])

    def test_queued_upload_disconnect_releases_capacity(self):
        self.start("--workers", "1", "--queue", "1")
        active = self.hold()
        with self.connect() as cancelled:
            cancelled.sendall(b"POST /cancelled HTTP/1.1\r\nHost: test\r\n"
                              b"Content-Length: 40000\r\n\r\npartial")
            self.assertEqual(self.get("/excess")[0], 503)
            cancelled.shutdown(socket.SHUT_WR)
            cancelled.settimeout(2)
            # The supervisor notices EOF while Hyper has paused body reads.
            while cancelled.recv(1024):
                pass
        queued = self.send("/queued")
        self.touch("release")
        self.assertEqual(self.read(active), (200, b"/hold"))
        self.assertEqual(self.read(queued), (200, b"/queued"))
        self.assertEqual([e.split()[1] for e in self.events()], ["boot", "/hold", "/queued"])

    def test_queue_timeout_never_dispatches(self):
        self.start("--workers", "1", "--queue", "1", "--queue-timeout-ms", "200")
        active = self.hold()
        waiting = self.send("/expired")
        self.assertFalse(select.select([waiting], [], [], .05)[0])
        self.assertEqual(self.read(waiting)[0], 503)
        self.touch("release")
        self.assertEqual(self.read(active)[0], 200)
        self.assertEqual(self.get("/after")[2], b"/after")
        self.assertFalse(any("/expired" in e for e in self.events()))

    def test_idle_failure_and_bounded_restarts(self):
        self.start(PHPC_WORKERS="3")
        self.assertEqual(len(self.workers()), 3)
        deny = self.touch("deny")
        pid = self.workers()[0]
        os.kill(pid, signal.SIGKILL)
        wait_for(lambda: gone(pid))
        self.assertFalse(self.ready())
        self.assertEqual(self.get("/survivor")[2], b"/survivor")
        wait_for(lambda: len(self.workers()) >= 4)
        time.sleep(.2)
        self.assertEqual(len(self.workers()), 4)
        deny.unlink()
        wait_for(self.ready)
        self.assertEqual(len(self.workers()), 5)

    def test_no_replay_before_or_after_headers(self):
        self.start("--workers", "1")
        self.assertEqual(self.get("/crash", "POST")[0], 502)
        client = self.send("/partial")
        with http.client.HTTPResponse(client) as response:
            response.begin()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(8), b"/partial")
            self.touch("release")
            with self.assertRaises(http.client.IncompleteRead):
                response.read()
        self.assertEqual(self.get("/after")[2], b"/after")
        events = [e.split()[1] for e in self.events() if " /" in e]
        self.assertEqual(events, ["/crash", "/partial", "/after"])

    def test_ctrl_c_drains_active_and_rejects_waiters(self):
        self.start("--workers", "1", "--queue", "1")
        active = self.hold()
        waiting = self.send("/waiting")
        self.assertEqual(self.get("/excess")[0], 503)
        os.killpg(self.proc.pid, signal.SIGINT)
        self.assertEqual(self.read(waiting)[0], 503)
        self.assertFalse(self.ready())
        with self.assertRaises(ConnectionRefusedError):
            self.connect()
        self.touch("release")
        self.assertEqual(self.read(active), (200, b"/hold"))
        self.assertEqual(self.proc.wait(3), 0)
        self.assertFalse(any("/waiting" in e for e in self.events()))

    def test_term_during_startup_reaps_unready_workers(self):
        self.touch("delay")
        self.proc = subprocess.Popen([self.binary, "--port", "0"], cwd=self.log.parent,
                                     env={}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.stop)
        wait_for(lambda: self.log.exists() and len(self.workers()) == 2)
        self.proc.terminate()
        self.assertEqual(self.proc.wait(3), 0)
        self.assertEqual(self.proc.stdout.read(), b"")

    def test_term_deadline_reaps_all_workers(self):
        self.start("--drain-timeout-ms", "250")
        self.assertEqual(len(self.workers()), 2)
        self.hold()
        self.hold()
        self.proc.terminate()
        self.assertEqual(self.proc.wait(3), 0)
        self.assertIn(b"shutdown deadline", self.proc.stderr.readline())


if __name__ == "__main__":
    unittest.main(verbosity=2)

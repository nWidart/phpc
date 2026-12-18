"""Build the static library, link a C host, and drive it over loopback TCP."""
import http.client
import json
import os
from pathlib import Path
import select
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


class Transport(unittest.TestCase):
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
        cls.consumer = Path(tmp.name) / "consumer"
        libs = ["-liconv"] if sys.platform == "darwin" else ["-ldl", "-lrt", "-lutil"]
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Iinclude",
                        "tests/consumer.c", archive, *libs, "-lpthread", "-lm",
                        "-o", cls.consumer], cwd=ROOT, check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "events"

    def start(self, *, address="", port=0, timeout=5000, request=0, response=0,
              worker=WORKER, startup="", error=None):
        args = [self.consumer, worker, address, str(port), str(timeout),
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


if __name__ == "__main__":
    unittest.main(verbosity=2)

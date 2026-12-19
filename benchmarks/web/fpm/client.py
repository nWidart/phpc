"""Loopback HTTP clients. Run inside the isolated network namespace via compare.py."""
from http.client import HTTPConnection, HTTPException
from http.cookies import SimpleCookie
import json
import multiprocessing as mp
import sys
from time import monotonic_ns

from run import COMPUTE

MIX = ("cart", "add", "forbidden", "cart", "quote", "overflow", "missing", "cart")
OVERFLOW = b"add(): Return value must be of type int, float returned"


def login(user):
    conn = HTTPConnection("127.0.0.1", 8080, timeout=6)
    start = monotonic_ns()
    conn.request("POST", "/login", f"user={user}", {"Content-Type": "application/x-www-form-urlencoded"})
    response = conn.getresponse()
    body = response.read()
    elapsed = monotonic_ns() - start
    assert (response.status, body) == (200, f"welcome {user}".encode()), (response.status, body)
    cookie, = response.headers.get_all("Set-Cookie")
    jar = SimpleCookie(cookie)
    sid = jar["PHPSESSID"]
    assert sid.value and sid["path"] == "/" and sid["httponly"] and len(jar) == 1
    conn.close()
    return sid.value, elapsed


def outcome(status, body, expected, cookies):
    if status in (408, 504):
        return "timeout"
    if status in (429, 503):
        return "rejected"
    if status != expected[0]:
        return "status"
    if body != expected[1]:
        return "body"
    return "cookie" if cookies else "ok"


class User:
    def __init__(self, user):
        self.user = user
        self.sid, self.first_ns = login(user)
        self.conn = HTTPConnection("127.0.0.1", 8080, timeout=6)
        self.items = 0

    def request(self, route):
        path = "/" + route
        data = None
        headers = {"Cookie": "PHPSESSID=" + self.sid}
        if route == "quote":
            path, status, body = COMPUTE
        elif route in ("add", "forbidden"):
            path = "/add"
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            if route == "add":
                data = f"user={self.user}"
                status, body = 200, f"added {self.user}".encode()
            else:
                data = f"user={self.user + 1}"
                status, body = 403, b"wrong cart"
        elif route == "cart":
            status, body = 200, f"{self.user}:{self.items}".encode()
        elif route == "guard":
            status, body = 200, b"42"
        elif route == "overflow":
            status, body = 422, OVERFLOW
        else:
            assert route == "missing"
            status, body = 404, b"missing"
        start = monotonic_ns()
        try:
            self.conn.request("POST" if data else "GET", path, data, headers)
            response = self.conn.getresponse()
            actual = response.read()
            end = monotonic_ns()
            code = response.status
            result = outcome(code, actual, (status, body), response.headers.get_all("Set-Cookie"))
            if route == "add" and result == "ok":
                self.items += 1
        except (HTTPException, OSError) as exc:
            end = monotonic_ns()
            code = 0
            result = "timeout" if isinstance(exc, TimeoutError) else "transport"
            self.conn.close()
        return route, code, result, start, end - start

    def check(self, *routes):
        for route in routes:
            row = self.request(route)
            assert row[2] == "ok", row


def verify():
    alice, bob = User(1), User(2)
    assert alice.sid != bob.sid
    alice.check("cart", "forbidden", "cart", "add")
    bob.check("cart", "add", "add", "cart", "missing")
    alice.check("cart")
    alice.conn.request("GET", "/profile")
    profile = alice.conn.getresponse()
    assert profile.status == 200
    print(json.dumps(json.loads(profile.read())), flush=True)
    for route in ("quote", "guard", "overflow"):
        input()  # Host checks the preceding trace before allowing the next route.
        alice.check(route, "cart")
        print(route, flush=True)


def drive(user, routes, cycles, seconds, ready, start, finished, output):
    client = User(user)
    for _ in range(5):
        client.check(*routes)
    ready.wait(30)
    assert start.wait(30)
    rows = []
    deadline = monotonic_ns() + seconds * 10**9
    for _ in range(cycles):
        rows.extend(client.request(route) for route in routes)
        if seconds and monotonic_ns() >= deadline:
            break
    # Postflight reads and sample transfer must not contend with slower clients.
    ready.wait(90)
    assert finished.wait(30)
    output.send((user, rows, client.request("cart")[2]))
    output.close()


def load(base, name, clients, cycles, seconds):
    routes = MIX if name == "mixed" else (name,)
    ctx = mp.get_context("fork")
    ready = ctx.Barrier(clients + 1)
    start = ctx.Event()
    finished = ctx.Event()
    processes = []
    for user in range(base, base + clients):
        reader, writer = ctx.Pipe(False)
        proc = ctx.Process(target=drive, args=(user, routes, cycles, seconds, ready, start, finished, writer))
        proc.start()
        writer.close()
        processes.append((proc, reader))
    ready.wait(30)
    print("ready", flush=True)
    input()
    start.set()
    ready.wait(90)
    print("done", flush=True)
    input()
    finished.set()
    results = [reader.recv() for _, reader in processes]
    for proc, _ in processes:
        proc.join()
        assert proc.exitcode == 0
    print(json.dumps(results))


if __name__ == "__main__":
    if sys.argv[1] == "verify":
        verify()
    elif sys.argv[1] == "cold":
        print(User(0).first_ns)
    else:
        load(int(sys.argv[1]), sys.argv[2], *map(int, sys.argv[3:]))

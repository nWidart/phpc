"""Check same-session Laravel requests across four persistent workers.

Run concurrent_auth.py STOCK_AUTH_PHP STANDALONE with the moved auth fixture
and its standalone build. Each group shares one memory store and APP_KEY.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import http.client
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Barrier
from urllib.parse import unquote

sys.dont_write_bytecode = True
from auth import request, worker
from memory_owner import owner


class CheckFailed(Exception):
    """Only fixed diagnostics, never worker output or cookies."""


def state(before, after, visit):
    return dict(before=before, after=after, visit=visit, rotated=before != after)


def race_request(client, path, jar, padding):
    # Unlike auth.request, the expected visit or status depends on which
    # worker acquired the session first. Check those across the whole batch.
    post = path == "/logout"
    data = f"{'POST' if post else 'GET'} {path} HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n"
    if post:
        data += "X-XSRF-TOKEN: " + unquote(jar["XSRF-TOKEN"]) + "\r\n"
    data += f"Cookie: laravel-session={jar['laravel-session']}; XSRF-TOKEN={jar['XSRF-TOKEN']}\r\n\r\n"
    client.sendall(data.encode("ascii"))
    with http.client.HTTPResponse(client) as response:
        response.begin()
        if response.version != 11 or response.will_close or response.length is None:
            raise CheckFailed("bad HTTP framing")
        if padding and response.status in (200, 409) and response.getheader("X-Probe-Padding") != str(padding):
            raise CheckFailed("session payload verification missing")
        body = json.loads(response.read())
        fields = response.headers.get_all("Set-Cookie", [])
    cookies = dict(field.split(";", 1)[0].split("=", 1) for field in fields)
    names = {"laravel-session"} if response.status == 419 else {"laravel-session", "XSRF-TOKEN"}
    if len(fields) != len(names) or cookies.keys() != names:
        raise CheckFailed("unexpected cookie set")
    for name, value in cookies.items():
        envelope = json.loads(base64.b64decode(unquote(value), validate=True))
        if value == jar[name] or not all(envelope.get(k) for k in ("iv", "value", "mac")):
            raise CheckFailed("expected fresh encrypted cookies")
    return response.status, body, {**jar, **cookies}


def race(clients, path, jars, padding):
    gate = Barrier(4, timeout=10)

    def send(client, jar):
        gate.wait()
        return race_request(client, path, jar, padding)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(send, clients, jars))


def increments(clients, jars, first, padding):
    rows = race(clients, "/private", jars, padding)
    visits = []
    for status, body, _ in rows:
        visit = body.get("visit")
        if status != 200 or type(visit) is not int or body != state(1, 1, visit):
            raise CheckFailed("unexpected protected response")
        visits.append(visit)
    if sorted(visits) != list(range(first, first + 4)):
        raise CheckFailed("missing or duplicate concurrent visits")
    if len({jar["laravel-session"] for _, _, jar in rows}) != 4:
        raise CheckFailed("expected distinct renewed session cookies")
    return [cookies for _, _, cookies in rows]


def scenario(clients, replace, padding):
    # Bootstrap both identities across workers and warm all four before racing.
    guest = request(clients[0], "/who", {}, 200, state(None, None, 1))
    original = request(clients[1], "/login/1", guest, 200, state(None, 1, 2))
    other = request(clients[2], "/who", {}, 200, state(None, None, 1))
    other = request(clients[3], "/login/2", other, 200, state(None, 2, 2))
    denied = {"message": "Unauthenticated."}
    mismatch = {"message": "CSRF token mismatch."}
    request(clients[3], "/private", guest, 401, denied)

    renewed = increments(clients, [original] * 4, 3, padding)
    # Different ciphertexts for the same ID must still contend on one lock.
    renewed = increments(clients, [original, *renewed[:3]], 7, padding)
    failed = []
    for status, body, jar in race(clients, "/fail", [original] * 4, padding):
        if status != 409 or body != {"message": "Conflict for 1"}:
            raise CheckFailed("unexpected failed action response")
        failed.append(jar)

    # Each failed action saved one increment. A fresh process must see all four.
    replace()
    latest = request(clients[1], "/private", failed[0], 200, state(1, 1, 15))
    request(clients[0], "/logout", other, 419, mismatch, token=latest["XSRF-TOKEN"])
    request(clients[1], "/private", other, 200, state(2, 2, 3))

    # Only the winner can invalidate the session. Subsequent requests with
    # the old token must fail CSRF validation before reaching the action.
    stale = [original, renewed[0], failed[2], latest]
    rows = race(clients, "/logout", stale, padding)
    if sorted(status for status, _, _ in rows) != [200, 419, 419, 419]:
        raise CheckFailed("expected exactly one successful logout")
    for status, body, jar in rows:
        if body != (state(1, None, 16) if status == 200 else mismatch):
            raise CheckFailed("unexpected logout response")
        if status == 200:
            request(clients[2], "/who", jar, 200, state(None, None, 1))
    for client, jar in zip(clients, stale):
        request(client, "/private", jar, 401, denied)
    request(clients[0], "/who", original, 200, state(None, None, 1))
    request(clients[3], "/private", other, 200, state(2, 2, 4))


def run(label, commands, padding):
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    with ExitStack() as stack:
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        cache = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(owner(commands[0], directory, key, cache=cache))

        def start(slot, command):
            cmd = ["/usr/bin/env", f"PHPC_SESSION_DIR={directory}", "PHPC_SESSION_MEMORY=1",
                   f"PHPC_SESSION_PADDING={padding}", *command]
            return slot.enter_context(worker(label, cmd, key=key, cache=cache))

        slot = stack.enter_context(ExitStack())
        clients = [start(slot if i == 1 else stack, command) for i, command in enumerate(commands)]

        def replace():
            slot.close()
            clients[1] = start(slot, commands[1])

        scenario(clients, replace, padding)
    print(f"{label}: concurrent auth passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_auth_php", type=Path, metavar="STOCK_AUTH_PHP")
    parser.add_argument("standalone", type=Path, metavar="STANDALONE")
    parser.add_argument("--payload-bytes", type=int, default=0, help="extra session bytes (0 to 15360)")
    args = parser.parse_args()
    if not 0 <= args.payload_bytes <= 15360:
        parser.error("payload must be between 0 and 15360 bytes")
    label = "setup"
    try:
        php = Path(shutil.which("php")).resolve(strict=True)
        stock = [str(php), "-n", str(args.stock_auth_php.resolve(strict=True))]
        standalone = [str(args.standalone.resolve(strict=True))]
        for label, commands in (("stock", [stock] * 4), ("standalone", [standalone] * 4),
                                ("mixed", [stock, standalone] * 2)):
            run(label, commands, args.payload_bytes)
    except CheckFailed as error:
        raise SystemExit(f"{label}: concurrent auth failed ({error})") from None
    except Exception as error:
        raise SystemExit(f"{label}: concurrent auth failed ({type(error).__name__})") from None


if __name__ == "__main__":
    main()

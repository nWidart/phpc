"""Check Laravel auth isolation on one persistent worker per runtime.

Copy auth.php into a private copy of the framework fixture, build it with
phpc standalone --composer-vm --laravel-http=actions,session,cookies,history,transients,routes,wire
and move the fixture aside. Run auth.py MOVED_FIXTURE/auth.php [STANDALONE].
"""
import argparse
import base64
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
from urllib.parse import unquote

sys.dont_write_bytecode = True
from loopback import connected


def request(client, path, jar, status, expected, *, token=None):
    post = path.startswith("/login/") or path == "/logout"
    data = f"{'POST' if post else 'GET'} {path} HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n"
    if post:
        data += "X-XSRF-TOKEN: " + unquote(token or jar["XSRF-TOKEN"]) + "\r\n"
    if jar:
        data += f"Cookie: laravel-session={jar['laravel-session']}; XSRF-TOKEN={jar['XSRF-TOKEN']}\r\n"
    client.sendall((data + "\r\n").encode("ascii"))
    with http.client.HTTPResponse(client) as response:
        response.begin()
        if response.status != status or response.will_close or response.length is None:
            raise ValueError(f"{path}: unexpected HTTP response (status {response.status})")
        if json.loads(response.read()) != expected:
            raise ValueError(f"{path}: unexpected identity, session state or error body")
        fields = response.headers.get_all("Set-Cookie", [])
    cookies = dict(field.split(";", 1)[0].split("=", 1) for field in fields)
    # A rejected CSRF token short-circuits XSRF cookie issuance.
    names = {"laravel-session"} if status == 419 else {"laravel-session", "XSRF-TOKEN"}
    if len(fields) != len(names) or cookies.keys() != names:
        raise ValueError(f"{path}: unexpected cookie set")
    for name, value in cookies.items():
        envelope = json.loads(base64.b64decode(unquote(value), validate=True))
        if not all(envelope.get(key) for key in ("iv", "value", "mac")) or value == jar.get(name):
            raise ValueError(f"{path}: expected fresh encrypted {name}")
    return {**jar, **cookies}


def scenario(client, send=request):
    jars = {}

    def check(slot, path, before, after, visit):
        expected = dict(before=before, after=after, visit=visit, rotated=before != after)
        jars[slot] = send(client, path, jars.get(slot, {}), 200, expected)

    check("a", "/who", None, None, 1)
    check("a", "/login/1", None, 1, 2)
    check("guest", "/who", None, None, 1)
    check("b", "/who", None, None, 1)
    jars["b"] = send(client, "/login/2", jars["b"], 419, {"message": "CSRF token mismatch."},
                        token=jars["a"]["XSRF-TOKEN"])
    check("b", "/login/2", None, 2, 2)
    check("a", "/private", 1, 1, 3)
    jars["guest"] = send(client, "/private", jars["guest"], 401, {"message": "Unauthenticated."})
    check("b", "/private", 2, 2, 3)
    jars["a"] = send(client, "/fail", jars["a"], 409, {"message": "Conflict for 1"})
    check("guest", "/who", None, None, 2)
    check("b", "/private", 2, 2, 4)
    check("a", "/private", 1, 1, 5)  # Failed action also incremented the session.
    jars["stale"] = jars["a"]
    check("a", "/logout", 1, None, 6)
    check("b", "/private", 2, 2, 5)
    check("a", "/who", None, None, 1)
    check("stale", "/who", None, None, 1)
    check("b", "/private", 2, 2, 6)


@contextmanager
def worker(label, command, cache=None, key=None, *, timings=None):
    with tempfile.TemporaryDirectory() as state:
        # Keep CSRF enabled. Laravel skips verification under APP_ENV=testing.
        env = dict(PATH="", TMPDIR=cache or state, PHPC_STATE_DIR=state,
                   APP_ENV="probe", APP_DEBUG="false", LOG_CHANNEL="stderr",
                   APP_KEY=key or "base64:" + base64.b64encode(os.urandom(32)).decode())
        client, server = connected()
        client.settimeout(60)
        with client, server, tempfile.TemporaryFile(dir=state) as log, subprocess.Popen(
            command + ["--auth-timed" if timings is not None else "--auth"], stdin=server, stdout=server, stderr=log, cwd=state, env=env,
            start_new_session=True,
        ) as proc:
            server.close()
            try:
                yield client
                client.shutdown(socket.SHUT_WR)
                if proc.wait(timeout=10) or log.tell() or client.recv(1):
                    raise RuntimeError(f"{label}: worker exit, stderr or framing failure")
                if timings is not None:
                    timings.extend(struct.iter_unpack("<4Q", (Path(state) / "timings.bin").read_bytes()))
            finally:
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait()


def run(label, command):
    with worker(label, command) as client:
        scenario(client)
    print(f"{label}: auth isolation passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path, help="auth.php in the Laravel fixture")
    parser.add_argument("standalone", nargs="?", type=Path)
    args = parser.parse_args()
    run("stock", [shutil.which("php"), "-n", args.stock.resolve(strict=True)])
    if args.standalone:
        run("standalone", [args.standalone.resolve(strict=True)])

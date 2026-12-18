#!/usr/bin/env python3
"""Independent v1 peer. Some targets deliberately violate the contract."""
import io
import json
import os
import socket
import struct
import sys
import time

assert sys.argv[1:] == ["--phpc-worker"]
pipe = socket.socket(fileno=int(os.environ.pop("PHPC_WORKER_FD")))
assert pipe.family == socket.AF_UNIX
pipe.set_inheritable(False)
frame = struct.Struct("!BBQI")
chunk = 16384
pid = os.getpid()


def record(event):
    with open(os.environ["EVENTS"], "a") as out:
        print(pid, event, file=out)


def check_sockets():
    # The listener exists before the worker starts. On replacement there is
    # also an accepted TCP connection. Neither may survive exec.
    for fd in os.listdir("/dev/fd"):
        try:
            sock = socket.socket(fileno=int(fd))
        except OSError:
            continue
        try:
            assert sock.family not in (socket.AF_INET, socket.AF_INET6)
        finally:
            sock.detach()


def read_exact(n):
    buf = bytearray()
    while len(buf) < n:
        part = pipe.recv(min(137, n - len(buf)))
        if not part:
            raise EOFError
        buf.extend(part)
    return bytes(buf)


def receive(request_id, kinds):
    version, kind, owner, length = frame.unpack(read_exact(frame.size))
    assert version == 1 and owner == request_id and kind in kinds
    if kind == 3:
        assert length == 0
    else:
        assert 0 < length <= (65536 if kind == 1 else chunk)
    return kind, read_exact(length)


def send(request_id, kind, data=b"", split=False):
    packet = frame.pack(1, kind, request_id, len(data)) + data
    if split:
        for i in range(len(packet)):
            pipe.sendall(packet[i:i+1])
    else:
        pipe.sendall(packet)


def field(data):
    return struct.pack("!I", len(data)) + data


def head(status=200, headers=()):
    return struct.pack("!HH", status, len(headers)) + b"".join(
        field(name) + field(value) for name, value in headers
    )


def metadata(data):
    stream = io.BytesIO(data)

    def number(fmt):
        return struct.unpack(fmt, stream.read(struct.calcsize(fmt)))[0]

    def text():
        return stream.read(number("!I")).decode("latin1")

    info = dict(method=text(), target=text(), version=text(), scheme=text(),
                local=[text(), number("!H")], peer=[text(), number("!H")])
    info["headers"] = [(text(), text()) for _ in range(number("!H"))]
    assert not stream.read()
    return info


def exchange(i):
    _, data = receive(i, [1])
    info = metadata(data)
    path = info["target"]
    record(f"start {i} {path}")
    if path == "/no-read":
        time.sleep(60)
    body = bytearray()
    while True:
        kind, data = receive(i, [2, 3])
        if kind == 3:
            break
        if not body:
            record("receiving")
        body.extend(data)
    record(f"end {i} {path}")
    if path == "/hang":
        time.sleep(60)
    if path == "/crash":
        sys.exit(42)
    if path == "/partial":
        pipe.sendall(frame.pack(1, 4, i, 8) + b"x")
        sys.exit(1)
    if path == "/bad-version":
        pipe.sendall(frame.pack(2, 4, i, 4) + head())
        return
    if path == "/bad-id":
        send(i + 1, 4, head())
        return
    if path == "/oversize":
        pipe.sendall(frame.pack(1, 4, i, 65537))
        time.sleep(60)  # supervisor must reject before reading a payload
    if path == "/bad-order":
        send(i, 5, b"x")
        return
    if path == "/unsolicited":
        # Queue a spurious response for the next id alongside the valid end.
        send(i, 4, head())
        pipe.sendall(frame.pack(1, 6, i, 0) +
                     frame.pack(1, 4, i+1, 4) + head(403) +
                     frame.pack(1, 6, i+1, 0))
        return
    if path == "/bad-end":
        send(i, 4, head())
        send(i, 6, b"x")
        return
    if path == "/large":
        send(i, 4, head())
        pipe.settimeout(.5)
        try:
            for _ in range(2048):
                send(i, 5, b"z" * chunk)
        except socket.timeout:
            record("blocked")
            time.sleep(60)
        record("drained")
        send(i, 6)
        return
    if path == "/stream":
        send(i, 4, head())
        send(i, 5, b"first")
        while not os.path.exists(os.environ["EVENTS"] + ".release"):
            time.sleep(.01)
        send(i, 5, b"last")
        send(i, 6)
        return

    status = 200
    headers = []
    if path.startswith("/meta"):
        body = json.dumps(info).encode()
    elif path == "/cookies":
        status = 302
        headers = [(b"Set-Cookie", b"a=1"), (b"Location", b"/home"),
                   (b"Set-Cookie", b"b=2; HttpOnly")]
        body = b"redirect"
    elif path in ("/204", "/205", "/304"):
        status = int(path[1:])
    elif path == "/stdout":
        print("worker stdout", flush=True)
        print("worker stderr", file=sys.stderr, flush=True)
        body = b"clean"
    elif path == "/wrong-length":
        headers = [(b"Content-Length", b"4")]
        body = b"abc"
    elif path == "/missing-end":
        headers = [(b"Content-Length", b"3")]
        body = b"abc"
    elif path == "/undeclared":
        body = b"12345"
    else:
        body = body or b"ok"
        headers = [(b"Content-Length", str(len(body)).encode())]
    send(i, 4, head(status, headers), split=path == "/split")
    for pos in range(0, len(body), chunk):
        send(i, 5, body[pos:pos+chunk], split=path == "/split")
    if path == "/missing-end":
        sys.exit(1)
    send(i, 6)


check_sockets()
record("boot")
mode = os.environ.get("STARTUP")
if mode == "hang":
    time.sleep(60)
send(0, 0 if mode != "invalid" else 6, split=True)
request_id = 1
try:
    while True:
        exchange(request_id)
        request_id += 1
except EOFError:
    pass

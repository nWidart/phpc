"""Check both quote peers over pipes and an inherited, full-duplex socket."""
import base64
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile

REQUEST = b"GET /quote HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n\r\n"
BODY = b'{"currency":"EUR","total":3699}'


def response(stream):
    assert stream.readline() == b"HTTP/1.1 200 OK\r\n"
    headers = {}
    while (line := stream.readline()) != b"\r\n":
        assert line.endswith(b"\r\n")
        name, value = line[:-2].split(b": ", 1)
        headers.setdefault(name.lower(), []).append(value)
    assert headers[b"content-type"] == [b"application/json"]
    assert headers[b"content-length"] == [str(len(BODY)).encode()]
    assert b"transfer-encoding" not in headers and b"connection" not in headers
    assert stream.read(len(BODY)) == BODY
    cookies = headers[b"set-cookie"]
    assert sorted(c.split(b"=", 1)[0] for c in cookies) == [b"XSRF-TOKEN", b"laravel_session"]
    return headers[b"x-request-id"][0]


def check(binary, cwd):
    env = dict(PATH=os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false",
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(),
               SESSION_DRIVER="memory", CACHE_STORE="memory", QUEUE_CONNECTION="sync",
               OTEL_SDK_DISABLED="true", LOG_CHANNEL="stderr")
    opts = dict(env=env, cwd=cwd, stderr=subprocess.PIPE)
    bench = subprocess.run([binary, "3"], stdout=subprocess.PIPE, timeout=10, check=True, **opts)
    assert bench.stdout == BODY + b"\n" and re.fullmatch(rb"[1-9]\d*\n", bench.stderr)

    cmd = [binary, "--pool"]
    for data in (b"", REQUEST[:-1], REQUEST.replace(b"quote", b"other"),
                 REQUEST.replace(b"\r\n", b"\n"), REQUEST[:-2] + b"Cookie: x=y\r\n\r\n"):
        result = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=10, **opts)
        assert result.returncode == (1 if data else 0)
        assert not result.stdout and not result.stderr

    for tail in (b"", REQUEST[:17], b"!"):
        client, child = socket.socketpair()
        with client, child, subprocess.Popen(cmd, stdin=child, stdout=child, **opts) as proc:
            child.close()
            client.settimeout(10)
            try:
                with client.makefile("rb") as stream:
                    client.sendall(REQUEST[:7])
                    client.sendall(REQUEST[7:])
                    ids = {response(stream)}  # Must arrive before the next write or EOF.
                    client.sendall(REQUEST * 3)
                    ids.update(response(stream) for _ in range(3))
                    assert len(ids) == 4
                    client.sendall(tail)
                    if tail != b"!":  # An invalid first byte must fail even without EOF.
                        client.shutdown(socket.SHUT_WR)
                    assert stream.read() == b""
                    assert proc.wait(timeout=10) == (1 if tail else 0)
                    assert proc.stderr.read() == b""
            finally:
                if proc.poll() is None:
                    proc.kill()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: check_pool.py GO_BINARY RUST_BINARY")
    for path in sys.argv[1:]:
        with tempfile.TemporaryDirectory() as work:
            check(Path(path).resolve(), work)
        print(f"{path} passed")

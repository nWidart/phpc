"""Single-worker, sequential HTTP/1.1 GETs alternating two cookie jars on loopback."""
import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from compare import HERE, NATIVE, summary
from paired import ACTION, SESSION


def connected():
    # Close the ephemeral listener before starting PHP. PHP inherits only
    # our connected socket via stdin/stdout and never accepts connections.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        client = socket.create_connection(listener.getsockname(), timeout=10)
        server, address = listener.accept()
        if address != client.getsockname():
            server.close()
            client.close()
            raise ValueError("unexpected loopback peer")
    for sock in (client, server):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return client, server


def request(sock, cookies):
    data = b"GET /quote HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n"
    if cookies:
        data += b"Cookie: " + cookies + b"\r\n"
    start = time.perf_counter_ns()
    sock.sendall(data + b"\r\n")
    with http.client.HTTPResponse(sock) as response:
        response.begin()
        body = response.read()
        elapsed = time.perf_counter_ns() - start
        fields = response.headers.get_all("Set-Cookie", [])
        if (response.status != 200 or response.will_close or response.version != 11
                or body != b'{"currency":"EUR","total":3699}' or len(fields) != 2):
            raise ValueError(f"unexpected HTTP response, status {response.status}")
    pairs = [value.split(";", 1)[0] for value in fields]
    if {pair.split("=", 1)[0] for pair in pairs} != {"XSRF-TOKEN", "laravel-session"}:
        raise ValueError("unexpected cookie names")
    return "; ".join(pairs).encode("ascii"), elapsed


def sample(cmd, env, n, expected=b""):
    client, server = connected()
    with client, server, subprocess.Popen(cmd + [str(n + 4)], stdin=server, stdout=server,
                                         stderr=subprocess.PIPE, env=env) as proc:
        server.close()
        jars = [None, None]
        times = []
        try:
            for i in range(n + 4):
                if i == 4:
                    start = time.perf_counter_ns()
                jars[i % 2], elapsed = request(client, jars[i % 2])
                if i >= 4:
                    times.append(elapsed)
            wall = time.perf_counter_ns() - start
            proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        if proc.returncode or proc.stderr.read() != expected or client.recv(1):
            raise ValueError(f"worker exit, trace or framing failure (status {proc.returncode})")
    return dict(wall_ns=wall, latency_ns=times)


def bench(args, tmp, result):
    commands = {"stock": ["php", "-n", HERE / "worker.php", args.stock]}
    for mode in ("di", "http", "both"):
        root = getattr(args, mode)
        if not root:
            continue
        commands[mode] = ["php", "-n", "-d", f"extension={root}/native.so", HERE / "worker.php", root / "app"]
    env = dict(PATH=os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false", LOG_CHANNEL="stderr",
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(), TMPDIR=str(tmp))
    for mode, cmd in commands.items():
        state = dict(env, PHPC_STATE_DIR=str(tmp / mode))
        sample(cmd, dict(state, PHPC_TRACE="1"), 2, b"" if mode == "stock" else NATIVE * 6)
        sample(cmd, dict(state, PHPC_HTTP_TRACE="1"), 2, b"phpc_http native 7\n" * 11 if mode in ("http", "both") else b"")
        if args.both:
            sample(cmd, dict(state, PHPC_ACTION_TRACE="1"), 2, ACTION * 6 if mode == "both" else b"")
            sample(cmd, dict(state, PHPC_SESSION_TRACE="1"), 2, SESSION * 6 if mode == "both" else b"")
        result["samples"][mode] = []

    result["load_start"] = os.getloadavg()
    for i in range(args.rounds):
        names = list(commands)
        shift = i // 2 % len(names)
        order = names[shift:] + names[:shift]
        if i % 2:
            order.reverse()
        result["order"].append(order)
        for mode in order:
            state = dict(env, PHPC_STATE_DIR=str(tmp / mode))
            result["samples"][mode].append(sample(commands[mode], state, args.requests))
    result["load_end"] = os.getloadavg()
    for mode, samples in result["samples"].items():
        times = [ns for s in samples for ns in s["latency_ns"]]
        result["stats"][mode] = dict(latency_ns=summary(times), requests_per_second=(
            1e9 * args.requests / statistics.mean(s["wall_ns"] for s in samples)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stock", "di", "http"):
        parser.add_argument("--"+name, type=lambda s: Path(s).resolve(), required=True)
    parser.add_argument("--both", type=lambda s: Path(s).resolve(), help="reusable HTTP with actions and session")
    parser.add_argument("--rounds", default=12, type=int)
    parser.add_argument("--requests", default=1000, type=int)
    args = parser.parse_args()
    if min(args.rounds, args.requests) < 1:
        parser.error("positive round and request counts required")
    result = dict(failed=True, cpus=os.cpu_count(), requests=args.requests, rounds=args.rounds,
                  order=[], samples={}, stats={})
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args, Path(tmp).resolve(), result)
        result["failed"] = False
    except (OSError, ValueError, subprocess.SubprocessError, http.client.HTTPException) as error:
        result["error"] = str(error)
    print(json.dumps(result, indent=2))
    return int(result["failed"])


if __name__ == "__main__":
    raise SystemExit(main())

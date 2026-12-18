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
from paired import ACTION, HISTORY, PACK, QUOTE_PIPELINE, SESSION, UNPACK, transient_trace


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
    # A full VM trace can exceed a pipe buffer before the first response.
    with client, server, tempfile.TemporaryFile() as log, subprocess.Popen(
        cmd + [str(n + 4)], stdin=server, stdout=server, stderr=log, env=env
    ) as proc:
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
        log.seek(0)
        trace = log.read()
        if "PHPC_VM_TRACE" in env:
            if not all(path in trace for path in (b"/Encryption/Encrypter.php\n", b"/Session/Store.php\n")):
                raise ValueError("Missing VM framework module")
            trace = b"".join(line for line in trace.splitlines(True) if not line.startswith(b"phpc_vm "))
        if proc.returncode or trace != expected or client.recv(1):
            raise ValueError(f"worker exit, trace or framing failure (status {proc.returncode})")
    return dict(wall_ns=wall, latency_ns=times)


def bench(args, tmp, result):
    if args.vm_pair:
        labels = ("all", "transients") if args.compare_transients else ("both", "all")
        if args.compare_pipeline:
            labels = ("transients", "pipeline")
        commands = {mode: [exe, "--embedded"] for mode, exe in zip(labels, args.vm_pair)}
    else:
        commands = {"stock": ["php", "-n", HERE / "worker.php", args.stock]}
        for mode in ("di", "http", "both", "all", "transients", "pipeline"):
            root = getattr(args, mode)
            if not root:
                continue
            commands[mode] = ["php", "-n", "-d", f"extension={root}/native.so", HERE / "worker.php", root / "app"]
    env = dict(PATH="" if args.vm_pair else os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false", LOG_CHANNEL="stderr",
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(), TMPDIR=str(tmp))
    for mode, cmd in commands.items():
        state = dict(env, PHPC_STATE_DIR=str(tmp / mode))
        sample(cmd, dict(state, PHPC_TRACE="1"), 2, b"" if mode == "stock" else NATIVE * 6)
        transients = mode in ("transients", "pipeline")
        complete = transients or mode == "all"
        planned = complete or mode == "both"
        http = planned or mode == "http"
        sample(cmd, dict(state, PHPC_HTTP_TRACE="1"), 2, b"phpc_http native 7\n" * 11 if http else b"")
        if args.vm_pair:
            sample(cmd, dict(state, PHPC_VM_TRACE="1"), 2)
        if "both" in commands or args.vm_pair:
            sample(cmd, dict(state, PHPC_ACTION_TRACE="1"), 2, ACTION * 6 if planned else b"")
            sample(cmd, dict(state, PHPC_SESSION_TRACE="1"), 2, SESSION * 6 if planned else b"")
        if "all" in commands or args.compare_pipeline:
            # First visit for each client has no cookies. Both are replayed on each subsequent GET.
            proof = PACK * 2 + (UNPACK + PACK) * 4
            sample(cmd, dict(state, PHPC_ENVELOPE_TRACE="1"), 2, proof if complete else b"")
            sample(cmd, dict(state, PHPC_HISTORY_TRACE="1"), 2, HISTORY * 6 if complete else b"")
        if "transients" in commands:
            proof = transient_trace(6) if transients else b""
            sample(cmd, dict(state, PHPC_TRANSIENT_TRACE="1"), 2, proof)
        if "pipeline" in commands:
            proof = QUOTE_PIPELINE * 6 if mode == "pipeline" else b""
            sample(cmd, dict(state, PHPC_PIPELINE_TRACE="1"), 2, proof)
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
        parser.add_argument("--"+name, type=lambda s: Path(s).resolve())
    parser.add_argument("--both", type=lambda s: Path(s).resolve(), help="reusable HTTP with actions and session")
    parser.add_argument("--all", type=lambda s: Path(s).resolve(), help="add cookies and history to --both")
    parser.add_argument("--transients", type=lambda s: Path(s).resolve(), help="add transients to --all")
    parser.add_argument("--pipeline", type=lambda s: Path(s).resolve(), help="add pipeline to --transients")
    comparison = parser.add_mutually_exclusive_group()
    comparison.add_argument("--compare-pipeline", action="store_true", help="use --vm-pair TRANSIENTS PIPELINE")
    comparison.add_argument("--compare-transients", action="store_true", help="use --vm-pair ALL TRANSIENTS")
    parser.add_argument("--vm-pair", nargs=2, type=lambda s: Path(s).resolve(), metavar=("REFERENCE", "CANDIDATE"),
                        help="compare two standalone VM executables built with worker.php as entry")
    parser.add_argument("--rounds", default=12, type=int)
    parser.add_argument("--requests", default=1000, type=int)
    args = parser.parse_args()
    if args.vm_pair:
        if any((args.stock, args.di, args.http, args.both, args.all, args.transients, args.pipeline)):
            parser.error("--vm-pair is a separate standalone comparison")
    elif not all((args.stock, args.di, args.http)):
        parser.error("provide --stock, --di and --http or --vm-pair")
    if (args.compare_transients or args.compare_pipeline) and not args.vm_pair:
        parser.error("comparison selector requires --vm-pair")
    if args.pipeline and not args.transients:
        parser.error("--pipeline requires --transients")
    if args.transients and not args.all:
        parser.error("--transients requires --all")
    if args.all and not args.both:
        parser.error("--all requires --both for comparison")
    if min(args.rounds, args.requests) < 1:
        parser.error("positive round and request counts required")
    result = dict(failed=True, standalone=bool(args.vm_pair), cpus=os.cpu_count(), requests=args.requests, rounds=args.rounds,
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

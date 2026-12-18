#!/usr/bin/env python3
"""Compare a phpc web executable with stock PHP and optional FrankenPHP over loopback HTTP."""

import argparse
import json
import math
import multiprocessing as mp
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

APP = Path(__file__).resolve().parent / "app"
STATIC = "/app.css"


def expected_total(lines):
    return sum((100 + (i & 7)) * (1 + (i & 3)) - (i & 1) for i in range(lines))


def quote(path, lines):
    body = json.dumps({"lines": lines, "total": expected_total(lines)}, separators=(",", ":"))
    return path, 200, body.encode()


# A light page measures per-request server overhead. The compute page runs
# 20,000 order lines, enough PHP work for the workers to become the bottleneck.
DYNAMIC = quote("/quote", 64)
COMPUTE = quote("/quote?lines=20000", 20000)
assert DYNAMIC[2] == b'{"lines":64,"total":16608}'


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def load():
    return list(os.getloadavg())


def percentile(values, p):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def summarize(samples):
    return {
        "count": len(samples),
        "p50_us": percentile(samples, 50) / 1000,
        "p95_us": percentile(samples, 95) / 1000,
        "p99_us": percentile(samples, 99) / 1000,
        "max_us": max(samples) / 1000,
        "over_2ms": sum(sample > 2_000_000 for sample in samples),
    }


def decode(raw):
    head, sep, body = raw.partition(b"\r\n\r\n")
    if not sep:
        raise ValueError("incomplete response headers")
    lines = head.split(b"\r\n")
    status = int(lines[0].split()[1])
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(b":")
        headers[name.strip().lower()] = value.strip()
    if headers.get(b"transfer-encoding", b"").lower() == b"chunked":
        out = bytearray()
        while True:
            size_line, _, body = body.partition(b"\r\n")
            size = int(size_line.split(b";")[0], 16)
            if size == 0:
                break
            out += body[:size]
            body = body[size + 2:]
        body = bytes(out)
    elif b"content-length" in headers and len(body) != int(headers[b"content-length"]):
        raise ValueError("short body")
    return status, headers, body


def fetch(port, path):
    request = (f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
               "Connection: close\r\n\r\n").encode()
    sock = socket.create_connection(("127.0.0.1", port))
    try:
        sock.sendall(request)
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        sock.close()
    return decode(b"".join(chunks))


def client(port, path, status, body, count, start, results):
    samples = []
    failures = 0
    error = None
    start.wait()
    for _ in range(count):
        begin = time.perf_counter_ns()
        try:
            got_status, _, got_body = fetch(port, path)
        except (OSError, ValueError) as exc:
            failures += 1
            error = error or repr(exc)
            continue
        samples.append(time.perf_counter_ns() - begin)
        if got_status != status or got_body != body:
            failures += 1
            error = error or f"HTTP {got_status}: {got_body[:80]!r}"
    results.put((samples, failures, error))


def drive(port, path, status, body, clients, count):
    """Run one closed-loop round: every client sends `count` sequential requests."""
    ctx = mp.get_context("fork")
    start = ctx.Event()
    results = ctx.Queue()
    procs = [ctx.Process(target=client, args=(port, path, status, body, count, start, results))
             for _ in range(clients)]
    for proc in procs:
        proc.start()
    time.sleep(0.05)
    begin = time.perf_counter_ns()
    start.set()
    collected = [results.get() for _ in procs]
    wall = time.perf_counter_ns() - begin
    for proc in procs:
        proc.join()
    samples = [s for part in collected for s in part[0]]
    failures = sum(part[1] for part in collected)
    errors = [part[2] for part in collected if part[2]]
    return wall, samples, failures, errors


class Server:
    def __init__(self, name, cmd, env, port, cwd, logdir):
        self.name = name
        self.port = port
        self.log = open(logdir / f"{name}.log", "wb")
        self.proc = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=self.log, stderr=self.log,
                                     start_new_session=True)
        deadline = time.monotonic() + 30
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"{name} exited with {self.proc.returncode} before listening")
            try:
                fetch(port, STATIC)
                return
            except (OSError, ValueError):
                if time.monotonic() > deadline:
                    raise RuntimeError(f"{name} did not start listening")
                time.sleep(0.1)

    def stop(self):
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait()
        self.log.close()


def stock_command(php, port, app):
    return [php, "-n", "-d", "zend_extension=opcache", "-d", "opcache.enable=1",
            "-d", "opcache.enable_cli=1", "-d", "opcache.file_update_protection=0",
            "-d", "opcache.jit=off", "-d", "opcache.jit_buffer_size=0",
            "-d", "display_errors=stderr", "-q", "-S", f"127.0.0.1:{port}", "-t", str(app)]


def caddyfile(path, port, app, workers):
    path.write_text(f"""{{
\tadmin off
\tauto_https off
\tfrankenphp {{
\t\tnum_threads {workers}
\t}}
}}

http://127.0.0.1:{port} {{
\troot * {app}
\tphp_server {{
\t\troot {app}
\t}}
}}
""")


def start_servers(args, workers, tmp, logdir):
    servers = {}
    port = free_port()
    servers["phpc"] = Server(
        f"phpc-{workers}", [str(args.site), "--host", "127.0.0.1", "--port", str(port),
                            "--workers", str(workers), "--queue", "64"],
        {"PATH": ""}, port, tmp, logdir)
    port = free_port()
    servers["stock"] = Server(
        f"stock-{workers}", stock_command(args.php, port, args.app),
        # PHP rejects PHP_CLI_SERVER_WORKERS=1. One worker is the default.
        {"PATH": os.environ.get("PATH", ""),
         **({"PHP_CLI_SERVER_WORKERS": str(workers)} if workers > 1 else {})},
        port, tmp, logdir)
    if args.frankenphp:
        port = free_port()
        config = tmp / f"Caddyfile-{workers}"
        caddyfile(config, port, args.app, workers)
        servers["frankenphp"] = Server(
            f"frankenphp-{workers}", [str(args.frankenphp), "run", "--config", str(config),
                                      "--adapter", "caddyfile"],
            {"PATH": "", "HOME": str(tmp)}, port, tmp, logdir)
    return servers


def preflight(args, tmp, logdir):
    """Trace both dynamic routes through the phpc executable and require native dispatch."""
    port = free_port()
    server = Server("phpc-trace", [str(args.site), "--port", str(port), "--workers", "1"],
                    {"PATH": "", "PHPC_TRACE": "1"}, port, tmp, logdir)
    try:
        status, _, body = fetch(port, DYNAMIC[0])
        compute = fetch(port, COMPUTE[0])
        static_status, headers, static_body = fetch(port, STATIC)
    finally:
        server.stop()
    trace = (logdir / "phpc-trace.log").read_text(errors="replace")
    native = [line for line in trace.splitlines() if " native" in line]
    css = (args.app / "app.css").read_bytes()
    ok = (status, body) == DYNAMIC[1:] and (compute[0], compute[2]) == COMPUTE[1:] \
        and static_status == 200 and static_body == css \
        and headers.get(b"content-type", b"").startswith(b"text/css") \
        and len(native) == 2  # one native call per dynamic request
    return {"ok": ok, "native_lines": native[:8], "native_count": len(native)}


def measure(servers, path, status, body, clients, rounds, requests, warmup, order_seed):
    results = {name: {"walls_ns": [], "samples": [], "failures": 0, "errors": []}
               for name in servers}
    for name, server in servers.items():
        _, _, failures, errors = drive(server.port, path, status, body, clients, warmup)
        results[name]["failures"] += failures
        results[name]["errors"] += errors
    names = list(servers)
    for index in range(rounds):
        shift = (index + order_seed) % len(names)
        order = names[shift:] + names[:shift]
        if index % 2:
            order.reverse()
        for name in order:
            wall, samples, failures, errors = drive(servers[name].port, path, status, body,
                                                    clients, requests)
            entry = results[name]
            entry["walls_ns"].append(wall)
            entry["samples"] += samples
            entry["failures"] += failures
            entry["errors"] += errors
    report = {}
    for name, entry in results.items():
        total = clients * requests * rounds
        report[name] = {
            "requests": total,
            "requests_per_second": total / (sum(entry["walls_ns"]) / 1e9),
            "round_requests_per_second": [clients * requests / (w / 1e9) for w in entry["walls_ns"]],
            "latency": summarize(entry["samples"]) if entry["samples"] else None,
            "failures": entry["failures"],
            "errors": entry["errors"][:5],
        }
    return report


def version(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
    except OSError as exc:
        return repr(exc)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="phpc build --web executable of benchmarks/web/app")
    parser.add_argument("--app", type=Path, default=APP)
    parser.add_argument("--php", default=shutil.which("php") or "php")
    parser.add_argument("--frankenphp", type=Path)
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2, 8])
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--requests", type=int, default=250, help="per client per round")
    parser.add_argument("--warmup", type=int, default=25, help="per client")
    args = parser.parse_args()
    args.site = args.site.resolve()
    args.app = args.app.resolve()

    report = {
        "platform": platform.platform(),
        "cpus": os.cpu_count(),
        "php": version([args.php, "-n", "-v"]).splitlines()[0],
        "frankenphp": version([str(args.frankenphp), "version"]) if args.frankenphp else None,
        "settings": {"workers": args.workers, "rounds": args.rounds,
                     "requests": args.requests, "warmup": args.warmup},
        "load_before": load(),
        "results": [],
        "failed": False,
    }
    with tempfile.TemporaryDirectory(prefix="phpc-web-bench-") as raw:
        tmp = Path(raw)
        logdir = tmp / "logs"
        logdir.mkdir()
        report["preflight"] = preflight(args, tmp, logdir)
        if not report["preflight"]["ok"]:
            report["failed"] = True
            json.dump(report, sys.stdout, indent=2)
            return 1
        css = (args.app / "app.css").read_bytes()
        for seed, workers in enumerate(args.workers):
            clients = 2 * workers
            servers = start_servers(args, workers, tmp, logdir)
            try:
                row = {"workers": workers, "clients": clients, "load_before": load()}
                row["dynamic"] = measure(servers, DYNAMIC[0], DYNAMIC[1], DYNAMIC[2], clients,
                                         args.rounds, args.requests, args.warmup, seed)
                row["compute"] = measure(servers, COMPUTE[0], COMPUTE[1], COMPUTE[2], clients,
                                         args.rounds, args.requests, args.warmup, seed)
                row["static"] = measure(servers, STATIC, 200, css, clients,
                                        args.rounds, args.requests, args.warmup, seed)
                row["load_after"] = load()
            finally:
                for server in servers.values():
                    server.stop()
            logs = {}
            for name, server in servers.items():
                text = Path(server.log.name).read_text(errors="replace")
                logs[name] = text[-2000:]
            row["server_logs"] = logs
            for kind in ("dynamic", "compute", "static"):
                if any(entry["failures"] for entry in row[kind].values()):
                    report["failed"] = True
            report["results"].append(row)
            print(f"workers={workers} done", file=sys.stderr)
    report["load_after"] = load()
    json.dump(report, sys.stdout, indent=2)
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())

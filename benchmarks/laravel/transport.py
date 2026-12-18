"""Measure header operations, worker phases and returning-client throughput separately."""
import argparse
import base64
from collections import Counter
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from compare import HERE, NATIVE, QUOTE, launch, summary
from loopback import connected

CASES = {
    "q": ("/quote", 200, QUOTE),
    "s": ("/catalog/status", 200, {"status": "ok"}),
    "a": ("/items/east/7", 200, {"zone": "east", "sku": "ID-7"}),
    "b": ("/items/west/0", 200, {"zone": "west", "sku": "ID-0"}),
    "e": ("/items/north/8", 404, {"message": "Case [north] not found on Backed Enum [Zone]."}),
    "m": ("/absent", 404, {"message": "The route absent could not be found."}),
}
CYCLE = "qsabqaqsbqebqsamqbsq"
WARM = "qqqq" + CYCLE
BUILDS = ("base", "candidate")
MODES = {"tcp": (True, 1), "local": (False, 1), "rolling": (True, 2), "batch": (True, 4)}
PHASES = ("wait_line", "parse", "create", "handle", "terminate", "reset", "serialize", "write", "active")


class SharedReader:
    """Let HTTPResponse read ahead without losing the next response on close."""
    def __init__(self, stream):
        self.read = stream.read
        self.readline = stream.readline

    def makefile(self, mode):
        return self

    def close(self):
        pass


def read_response(reader, case):
    _, status, expected = CASES[case]
    with http.client.HTTPResponse(reader) as response:
        response.begin()
        body = response.read()
        received = time.perf_counter_ns()
        cookies = response.headers.get_all("Set-Cookie", [])
        if (response.status != status or response.will_close or response.version != 11
                or response.headers.get_all("Content-Length") != [str(len(body))]
                or response.headers.get("Transfer-Encoding") is not None
                or response.headers.get_content_type() != "application/json" or json.loads(body) != expected):
            raise ValueError(f"{case} response mismatch")
    if case == "m" and not cookies:
        return received, None
    pairs = [c.split(";", 1)[0] for c in cookies]
    if (case == "m" or len(pairs) != 2 or {p.split("=", 1)[0] for p in pairs} != {"XSRF-TOKEN", "laravel-session"}
            or any(not p.partition("=")[2] for p in pairs)):
        raise ValueError(f"{case} cookie mismatch")
    return received, "; ".join(pairs).encode("ascii")


def sample(cmd, state, cycles, mode, profile=False, trace=False):
    tcp, width = MODES[mode]
    client, server = connected() if tcp else socket.socketpair()
    client.settimeout(10)
    script = WARM + CYCLE * cycles
    requests = {k: f"GET {p} HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n".encode()
                for k, (p, _, _) in CASES.items()}
    latencies = []
    jars = [None] * 4
    args = [*cmd, str(cycles), "profile" if profile else "run"]
    with client, server, client.makefile("rb") as stream, tempfile.TemporaryFile() as log, subprocess.Popen(
            args, stdin=server, stdout=server, stderr=log, env=state) as proc:
        server.close()
        reader = SharedReader(stream)
        try:
            # Drain warmup before starting the timer. The rolling pair
            # replaces one completed request at a time. A burst drains all
            # four before sending anything else. Each slot has a distinct jar.
            for lo, hi in [(0, len(WARM)), (len(WARM), len(script))]:
                sent = [0] * 4
                next_send = lo
                started = time.perf_counter_ns()
                for j in range(lo, hi):
                    end = min(j + width, hi) if mode == "rolling" or j == next_send else next_send
                    if next_send < end:
                        batch = []
                        for i in range(next_send, end):
                            jar = jars[i % 4]
                            cookie = b"Cookie: " + jar + b"\r\n" if jar else b""
                            batch.append(requests[script[i]] + cookie + b"\r\n")
                        data = b"".join(batch)
                        before = time.perf_counter_ns()
                        client.sendall(data)
                        for i in range(next_send, end):
                            sent[i % 4] = before
                        next_send = end
                    received, fresh = read_response(reader, script[j])
                    if fresh is not None:
                        jars[j % 4] = fresh
                    if j >= len(WARM):
                        latencies.append(received - sent[j % 4])
            wall = time.perf_counter_ns() - started
            proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        log.seek(0)
        err = log.read()
        if proc.returncode or stream.read(1):
            raise ValueError(f"worker exit {proc.returncode} or unexpected trailing bytes")
    if trace:
        return err
    if profile:
        phases = json.loads(err)
        if (tuple(phases) != PHASES or any(len(row) != cycles * len(CYCLE) or
                any(type(t) != int or t < 0 for t in row) for row in phases.values())):
            raise ValueError("invalid phase data")
        return phases
    if err:
        raise ValueError("unexpected worker stderr")
    return dict(wall_ns=wall, latency_ns=latencies)


def verify(args, tmp, states, commands):
    # Compare deterministic fixtures first. Never include secret cookie
    # bytes, session IDs or raw application stderr in benchmark artifacts.
    reference = {}
    for name in ("stock", *BUILDS):
        if name == "stock":
            prefix, root = ["php", "-n"], args.stock
        else:
            build = getattr(args, name)
            prefix, root = ["php", "-n", "-d", f"extension={build}/native.so"], build / "app"
        for check in ("check_request.php", "check_wire.php"):
            out, err, _ = launch([*prefix, HERE / check, root], tmp, states["stock"])
            if err or not out or out != reference.setdefault(check, out):
                raise ValueError(f"{name} {check} mismatch")
        out, err, _ = launch([*prefix, HERE / "headers.php", root, "1"], tmp, states["stock"], PHPC_WIRE_TRACE="1")
        # The second line serialization occurs after both requests.
        expected = b"phpc_wire lines\n" + b"phpc_wire server\nphpc_wire map\n" * 2 + b"phpc_wire lines\n"
        if err != (expected if name == "candidate" else b""):
            raise ValueError(f"{name} isolated header trace mismatch")
        digest = json.loads(out)["digest"]
        if digest != reference.setdefault("digest", digest):
            raise ValueError(f"{name} header digest mismatch")
        count = len(WARM + CYCLE)
        state = dict(states[name], PHPC_WIRE_TRACE="1", PHPC_TRACE="1")
        trace = sample(commands[name], state, 1, "tcp", trace=True)
        proof = Counter((NATIVE * (WARM + CYCLE).count("q")).splitlines()) if name != "stock" else Counter()
        if name == "candidate":
            proof.update({b"phpc_wire " + part: count for part in (b"server", b"map", b"lines")})
        if Counter(trace.splitlines()) != proof:
            raise ValueError(f"{name} worker trace mismatch")
        if name != "stock":
            vm = sample(commands[name], dict(states[name], PHPC_VM_TRACE="1"), 1, "tcp", trace=True)
            if (any(not line.startswith(b"phpc_vm ") for line in vm.splitlines())
                    or any(f"/http-foundation/{part}.php\n".encode() not in vm
                           for part in ("ServerBag", "HeaderBag", "ResponseHeaderBag"))):
                raise ValueError(f"{name} missing VM proof")
    return reference["digest"]


def stats(rows):
    latency = [t for row in rows for t in row["latency_ns"]]
    return dict(ns=summary(latency), over_2ms=sum(t > 2_000_000 for t in latency),
                per_second=1e9 * len(latency) / sum(row["wall_ns"] for row in rows))


def bench(args, tmp, result):
    env = dict(APP_ENV="testing", APP_DEBUG="false", LOG_CHANNEL="stderr", TMPDIR=str(tmp),
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode())
    states = {name: dict(env, PHPC_STATE_DIR=str(tmp / name), PATH="" if name != "stock" else os.environ["PATH"])
              for name in (*BUILDS, "stock")}
    commands = {name: [getattr(args, "vm_" + name), "--embedded"] for name in BUILDS}
    commands["stock"] = ["php", "-n", HERE / "transport.php", args.stock]
    digest = verify(args, tmp, states, commands)
    result["load_start"] = os.getloadavg()
    for i in range(args.rounds):
        names = BUILDS if i % 2 == 0 else BUILDS[::-1]
        for name in names:
            build = getattr(args, name)
            cmd = ["php", "-n", "-d", f"extension={build}/native.so", HERE / "headers.php", build / "app",
                   str(args.iterations)]
            out, err, _ = launch(cmd, tmp, states["stock"])
            times = json.loads(out)
            if err or times.pop("digest") != digest or set(times) != {"serialize", "create"} or min(times.values()) <= 0:
                raise ValueError("isolated header mismatch")
            for phase, ns in times.items():
                result["isolated"][phase][name].append(ns / args.iterations)
        modes = list(MODES)
        shift = i // 2 % len(modes)
        for mode in modes[shift:] + modes[:shift]:
            for name in names:
                result["running"] = [i, mode, name]
                row = sample(commands[name], states[name], args.cycles, mode)
                result["samples"][mode][name].append(row)
    result["load_end"] = os.getloadavg()
    del result["running"]
    for phase, pair in result["isolated"].items():
        result["stats"][phase] = {name: summary(rows) for name, rows in pair.items()}
        result["stats"][phase]["wins"] = sum(a > b for a, b in zip(pair["base"], pair["candidate"]))
    for mode, pair in result["samples"].items():
        result["stats"][mode] = {name: stats(rows) for name, rows in pair.items()}
        result["stats"][mode]["wins"] = sum(a["wall_ns"] > b["wall_ns"]
                                            for a, b in zip(pair["base"], pair["candidate"]))
        for name in BUILDS:
            phases = sample(commands[name], states[name], args.profile, mode, profile=True)
            result["phase_ns"][mode][name] = phases
            row = result["stats"][mode][name]
            row["phases_ns"] = {key: summary(values) for key, values in phases.items()}
            if mode != "tcp":
                control = result["stats"]["tcp"][name]["per_second"]
                row["vs_tcp_percent"] = 100 * (row["per_second"] / control - 1)
                row["vs_tcp_wins"] = sum(a["wall_ns"] > b["wall_ns"] for a, b in
                                         zip(result["samples"]["tcp"][name], pair[name]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stock", "base", "candidate", "vm_base", "vm_candidate"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--rounds", default=16, type=int)
    parser.add_argument("--cycles", default=40, type=int)
    parser.add_argument("--profile", default=50, type=int)
    parser.add_argument("--iterations", default=30000, type=int)
    args = parser.parse_args()
    if min(args.cycles, args.profile, args.rounds, args.iterations) < 1:
        parser.error("require positive sample counts")
    result = dict(failed=True, cpus=os.cpu_count(), options=vars(args), stats={},
                  isolated={k: {name: [] for name in BUILDS} for k in ("create", "serialize")},
                  samples={m: {name: [] for name in BUILDS} for m in MODES}, phase_ns={m: {} for m in MODES})
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args, Path(tmp).resolve(), result)
        result["failed"] = False
    except http.client.HTTPException as error:
        # A malformed status line or header can contain application data.
        result["error"] = type(error).__name__
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    print(json.dumps(result, default=str))
    return int(result["failed"])


if __name__ == "__main__":
    raise SystemExit(main())

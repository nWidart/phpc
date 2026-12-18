"""Warm route matching, binding and exceptions in two standalone VM workers."""
import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from compare import HERE, NATIVE, launch, summary
from loopback import connected

CASES = {
    "early": ("/quote", 200, {"currency": "EUR", "total": 3699}),
    "static": ("/catalog/status", 200, {"status": "ok"}),
    "bound": ("/items/east/7", 200, {"region": "east", "sku": "ID-7"}),
    "enum": ("/items/north/8", 404, {"message": "Case [north] not found on Backed Enum [Region]."}),
    "recover": ("/items/west/0", 200, {"region": "west", "sku": "ID-0"}),
    "missing": ("/absent", 404, {"message": "The route absent could not be found."}),
    "method": ("/submit", 405, {"message": "The GET method is not supported for route submit. Supported methods: POST."}),
}
BUILDS = ("base", "candidate")


def socket_sample(cmd, env, cycles):
    client, server = connected()
    samples = {case: [] for case in CASES}
    with client, server, tempfile.TemporaryFile() as log, subprocess.Popen(
        cmd, env=env, stdin=server, stdout=server, stderr=log
    ) as proc:
        server.close()
        try:
            for i in range(-1, cycles):
                if i == 0:
                    start = time.perf_counter_ns()
                for case, (path, status, expected) in CASES.items():
                    data = f"GET {path} HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n\r\n".encode()
                    before = time.perf_counter_ns()
                    client.sendall(data)
                    with http.client.HTTPResponse(client) as response:
                        response.begin()
                        body = response.read()
                        elapsed = time.perf_counter_ns() - before
                        if (response.status != status or response.version != 11 or response.will_close
                                or response.headers.get("Allow") != ("POST" if status == 405 else None)
                                or json.loads(body) != expected):
                            raise ValueError(f"{case} response mismatch")
                    if i >= 0:
                        samples[case].append(elapsed)
            wall = time.perf_counter_ns() - start
            proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        if proc.returncode or log.tell() or client.recv(1):
            raise ValueError("socket worker exit, stderr or framing mismatch")
    return dict(times=samples, total_ns=wall)


def checked(data, cycles, profile=False):
    result = json.loads(data)
    if list(result) != list(CASES):
        raise ValueError("wrong route order")
    for case, values in result.items():
        if profile:
            keys = {"match"}
            if case not in ("missing", "method"):
                keys.update(("bind", "substitute"))
            if CASES[case][1] != 200:
                keys.add("exception")
            if set(values) != keys:
                raise ValueError(f"invalid phases for {case}")
        for times in values.values() if profile else [values]:
            if len(times) != cycles or any(type(ns) is not int or ns <= 0 for ns in times):
                raise ValueError(f"invalid {case} samples")
    return result


def stats(samples):
    times = {key: [t for run in samples for t in run["times"][key]] for key in CASES}
    all_times = [t for case in times.values() for t in case]
    return dict(ns=summary(all_times), cases_ns={k: summary(v) for k, v in times.items()},
                over_2ms=sum(t > 2_000_000 for t in all_times),
                per_second=1e9 * len(all_times) / sum(s["total_ns"] for s in samples))


def bench(args, tmp, result):
    env = dict(APP_ENV="testing", APP_DEBUG="false", LOG_CHANNEL="stderr", TMPDIR=str(tmp),
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode())
    states = {name: dict(env, PHPC_STATE_DIR=str(tmp / name), PATH="" if name != "stock" else os.environ["PATH"])
              for name in (*BUILDS, "stock")}
    commands = {name: [getattr(args, name), "--embedded"] for name in BUILDS}
    commands["stock"] = ["php", "-n", HERE / "routes.php", args.stock]
    groups = [("live", 0), ("live", args.size), ("compiled", args.size)]
    for table, size in groups:
        key = f"{table}_{size}"
        group = result["groups"][key] = dict(profile_ns={}, kernel={}, tcp={})
        for name, prefix in commands.items():
            state = states[name]
            cmd = prefix + ["kernel", str(size), "1", table]
            out, err, _ = launch(cmd, tmp, state, PHPC_ROUTE_TRACE="1", PHPC_TRACE="1")
            checked(out, 1)
            # Five fixture GET routes plus the additional catalog. Two misses
            # per cycle also scan HEAD. The first cold scan compiles in Zend.
            scans = 0 if not size or name != "candidate" else (17 if table == "live" else 3)
            trace = f"phpc_route scan {size+5}\n".encode()
            if err.count(trace) != scans or err.replace(trace, b"") != (b"" if name == "stock" else NATIVE * 2):
                raise ValueError(f"{name} {key} trace mismatch: {err[:250]!r}")
            if name != "stock":
                _, proof, _ = launch(cmd, tmp, state, PHPC_VM_TRACE="1")
                modules = ["AbstractRouteCollection", "RouteCollection", "RouteParameterBinder"]
                if table == "compiled":
                    modules.append("CompiledRouteCollection")
                if any(f"/Routing/{module}.php\n".encode() not in proof for module in modules):
                    raise ValueError(f"{name} missing route VM module")
            out, err, _ = launch(prefix + ["profile", str(size), str(args.profile), table], tmp, state)
            if err:
                raise ValueError(f"{name} diagnostic stderr: {err[:150]!r}")
            group["profile_ns"][name] = checked(out, args.profile, True)

    result["load_start"] = os.getloadavg()
    for i in range(args.rounds):
        order = BUILDS if i % 2 == 0 else BUILDS[::-1]
        shift = i // 2 % len(groups)
        schedule = groups[shift:] + groups[:shift]
        for table, size in schedule:
            key = f"{table}_{size}"
            for mode in ("kernel", "tcp"):
                rows = result["groups"][key][mode]
                for name in order:
                    result["running"] = [i, key, mode, name]
                    cmd = commands[name] + [mode, str(size), str(args.cycles), table]
                    if mode == "tcp":
                        sample = socket_sample(cmd, states[name], args.cycles)
                    else:
                        out, err, _ = launch(cmd, tmp, states[name])
                        if err:
                            raise ValueError(f"kernel stderr: {err[:150]!r}")
                        times = checked(out, args.cycles)
                        sample = dict(times=times, total_ns=sum(map(sum, times.values())))
                    rows.setdefault(name, []).append(sample)
    result["load_end"] = os.getloadavg()
    del result["running"]
    for key, group in result["groups"].items():
        result["stats"][key] = {}
        for mode in ("kernel", "tcp"):
            rows = group[mode]
            pair = {name: stats(rows[name]) for name in BUILDS}
            pair["wins"] = sum(b["total_ns"] < a["total_ns"] for a, b in zip(rows["base"], rows["candidate"]))
            result["stats"][key][mode] = pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stock", *BUILDS):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--rounds", default=12, type=int)
    parser.add_argument("--cycles", default=100, type=int)
    parser.add_argument("--profile", default=500, type=int)
    parser.add_argument("--size", default=128, type=int)
    args = parser.parse_args()
    if args.size < 3 or min(args.rounds, args.cycles, args.profile) < 1:
        parser.error("require positive sample counts and at least three extra routes")
    result = dict(failed=True, cpus=os.cpu_count(), groups={}, stats={}, options=vars(args))
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args, Path(tmp).resolve(), result)
        result["failed"] = False
    except (OSError, ValueError, subprocess.SubprocessError, http.client.HTTPException) as error:
        result["error"] = str(error)
    print(json.dumps(result, default=str))
    return int(result["failed"])


if __name__ == "__main__":
    raise SystemExit(main())

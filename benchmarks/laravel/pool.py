"""Measure standalone Laravel and optional peers with the same bounded Rust driver."""
import argparse
import base64
import collections
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import tempfile
import time

DRIVER = Path(__file__).resolve().parents[2] / "target/release/examples/pool"
QUOTE = b"GET /quote HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n\r\n"


def preflight(php, env):
    with tempfile.TemporaryDirectory(dir=env["TMPDIR"]) as state:
        result = subprocess.run(
            [php, "--pool"], input=QUOTE * 2, capture_output=True, timeout=60,
            cwd=state, env=dict(env, PHPC_STATE_DIR=state, PHPC_TRACE="1",
                                PHPC_VM_TRACE="1", PHPC_WIRE_TRACE="1"),
        )
    trace = result.stderr.splitlines()
    modules = [line for line in trace if line.startswith(b"phpc_vm ")]
    calls = [line for line in trace if not line.startswith(b"phpc_vm ")]
    expected = [b"phpc_wire server", b"phpc_wire map", b"phpc_native_1 native",
                b"phpc_native_0 native", b"phpc_wire lines"] * 2
    if (result.returncode or calls != expected
            or b"phpc_vm vendor/laravel/framework/src/Illuminate/Routing/Router.php" not in modules
            or result.stdout.count(b'{"currency":"EUR","total":3699}') != 2):
        raise RuntimeError("standalone VM, wire or native preflight failed")
    return {"modules": len(modules), "calls": collections.Counter(x.decode() for x in calls)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("php", type=Path)
    parser.add_argument("--stock", type=Path, help="path to pool.php inside the original Laravel fixture")
    parser.add_argument("--go", type=Path)
    parser.add_argument("--rust", type=Path)
    parser.add_argument("--driver", type=Path, default=DRIVER)
    parser.add_argument("--workers", nargs="+", type=int, default=[1, 2, 4, 8, 12, 16])
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--requests", type=int, default=600, help="per worker per round")
    args = parser.parse_args()
    if (not 1 <= args.rounds <= 100 or not 20 <= args.requests <= 100000
            or args.requests % 20 or not all(1 <= w <= 32 for w in args.workers)
            or max(args.workers) * args.requests * args.rounds > 5000000):
        parser.error("use 1..32 workers, 1..100 rounds, 20..100000 requests in multiples of 20, at most 5M total per run")
    cases = [("php", "fresh", args.php)]
    for name in ("go", "rust"):
        if peer := getattr(args, name):
            cases.append((name, "fresh", peer))
    cases.append(("php", "returning", args.php))
    runs = []
    with tempfile.TemporaryDirectory() as cache:
        env = dict(PATH="", TMPDIR=cache, PHPC_POOL_CACHE=cache, APP_ENV="testing",
                   APP_DEBUG="false", LOG_CHANNEL="stderr",
                   APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode())
        start = time.monotonic_ns()
        proof = preflight(args.php.resolve(strict=True), env)
        proof["cold_wall_ns"] = time.monotonic_ns() - start
        if args.stock:
            php = shutil.which("php")
            if not php:
                parser.error("--stock requires php on PATH")
            wrapper = Path(cache) / "stock"
            entry = args.stock.resolve(strict=True)
            wrapper.write_text(f'#!/bin/sh\nexec {shlex.quote(str(Path(php).resolve()))} -n {shlex.quote(str(entry))} "$@"\n')
            wrapper.chmod(0o700)
            cases[0:0] = [("stock", mode, wrapper) for mode in ("returning", "fresh")]
        for i, workers in enumerate(args.workers):
            shift = i % len(cases)
            schedule = [(case, 2, 0) for case in cases[shift:] + cases[:shift]]
            if workers == 8:
                schedule.extend([(cases[-1], 1, 0), (cases[-1], 2, 2)])
            for (name, mode, binary), window, queue in schedule:
                cmd = [args.driver.resolve(strict=True), binary.resolve(strict=True), mode,
                       str(workers), str(window), str(queue), str(args.requests), str(args.rounds)]
                load = os.getloadavg()
                result = subprocess.run(cmd, capture_output=True, env=env, timeout=600)
                if result.returncode or result.stderr:
                    raise RuntimeError(f"{name} {mode} {workers}/{window}/{queue} failed "
                                       f"with status {result.returncode}: {result.stderr[:300]!r}")
                sample = json.loads(result.stdout)
                if sample["requests"] != workers * args.requests * args.rounds:
                    raise RuntimeError("incomplete sample")
                runs.append(dict(sample, runtime=name, load_start=load, load_end=os.getloadavg()))
    print(json.dumps(dict(system=platform.platform(), cpus=os.cpu_count(),
                          preflight=proof, runs=runs, failures=0)))


if __name__ == "__main__":
    main()

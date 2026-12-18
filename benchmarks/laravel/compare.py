"""Warm in-process GET /quote with the same PHP lifecycle for every PHP build."""
import argparse
import base64
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
QUOTE = {"currency": "EUR", "total": 3699}
NATIVE = b"phpc_native_1 native\nphpc_native_0 native\n"


def launch(cmd, cwd, env, **flags):
    start = time.monotonic_ns()
    proc = subprocess.run(cmd, cwd=cwd, env=dict(env, **flags), capture_output=True, timeout=120)
    wall = time.monotonic_ns() - start
    if proc.returncode:
        raise ValueError(f"{cmd[0]} exited {proc.returncode}: {proc.stdout[:200]!r} {proc.stderr[:300]!r}")
    return proc.stdout, proc.stderr, wall


def summary(values):
    return dict(p50=statistics.median(values), p95=sorted(values)[math.ceil(.95 * len(values)) - 1],
                maximum=max(values))


def bench(args, tmp, result):
    env = dict(PATH=os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false",
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(),
               SESSION_DRIVER="memory", CACHE_STORE="memory", QUEUE_CONNECTION="sync",
               OTEL_SDK_DISABLED="true", LOG_CHANNEL="stderr", TMPDIR=str(tmp))
    php = {"stock": (["php", "-n"], args.stock)}
    for label, root in (("control", args.control), ("di", args.di)):
        if root:
            php[label] = (["php", "-n", "-d", f"extension={root}/native.so"], root / "app")
    if args.http:
        php["http"] = (["php", "-n", "-d", f"extension={args.http}/native.so"], args.http / "app")
    cases = {k: cmd + [app / "request.php", "json"] for k, (cmd, app) in php.items()}
    cases.update({k: [path, "json"] for k, path in (("vm", args.vm), ("vm_di", args.vm_di),
                                                        ("vm_http", args.vm_http)) if path})
    peers = {k: [getattr(args, k)] for k in ("go", "rust") if getattr(args, k)}
    cases.update(peers)
    envs = {k: dict(env, PHPC_STATE_DIR=str(tmp / ("state-" + k))) for k in cases}
    for k in cases.keys() - php.keys() - peers.keys():
        envs[k]["PATH"] = ""

    def quote(k, n, **flags):
        out, trace, wall = launch(cases[k] + [str(n)], tmp, envs[k], **flags)
        if json.loads(out) != QUOTE:
            raise ValueError(f"{k} returned {out[:200]!r}")
        return trace, wall

    for k in cases:
        trace, _ = quote(k, 1, PHPC_TRACE="1")
        if k in peers:
            if not trace.strip().isdigit():
                raise ValueError(f"{k} trace {trace[:200]!r}")
            continue
        if trace != (b"" if k == "stock" else NATIVE):
            raise ValueError(f"{k} native trace {trace[:200]!r}")
        if k.startswith("vm"):
            trace, _ = quote(k, 1, PHPC_VM_TRACE="1")
            if b"phpc_vm vendor/laravel/framework/src/Illuminate/Foundation/Application.php\n" not in trace:
                raise ValueError(f"{k} missing framework VM proof")
            result["vm_loads"][k] = trace.count(b"phpc_vm ")
        if k in ("http", "vm_http"):
            trace, _ = quote(k, 3, PHPC_HTTP_TRACE="1")
            # Cold dispatch loads the sorter. First termination and both
            # halves of each subsequent request must use the native path.
            if trace != b"phpc_http native 7\n" * 5:
                raise ValueError(f"{k} middleware proof {trace[:200]!r}")
        if k in ("di", "vm_di", "http", "vm_http"):
            trace, _ = quote(k, 3, PHPC_DI_TRACE="1")
            if (b"phpc_di instance request\n" not in trace
                    or b"phpc_di construct App\\Services\\Pricing\n" not in trace):
                raise ValueError(f"{k} missing DI proof")
        result["samples"][k] = []

    for k in peers:
        result["samples"][k] = []
    probes = {"check_middleware.php": (2, 4), "check_cookies.php": (7, 7)}
    expected_probes = {}
    for k, (prefix, app) in php.items():
        for probe, (size, count) in probes.items():
            out, trace, _ = launch(prefix + [HERE / probe, app], tmp, envs[k], PHPC_HTTP_TRACE="1")
            proof = f"phpc_http native {size}\n".encode() * count if k == "http" else b""
            if trace != proof or not out or expected_probes.setdefault(probe, out) != out:
                raise ValueError(f"{k} {probe} mismatch, trace {trace[:200]!r}")
        out, trace, _ = launch(prefix + [HERE / "check.php", app], tmp, envs[k], PHPC_DI_TRACE="1")
        if k == "stock":
            expected = out
        if out != expected or (k not in ("di", "http") and trace):
            raise ValueError(f"{k} container behavior changed")
        if k in ("di", "http"):
            for key in (b"Service", b"PairOfServices", b"Fails"):
                if b"phpc_di construct " + key + b"\n" not in trace:
                    raise ValueError(f"missing constructor proof for {key!r}")

    result["load_start"] = os.getloadavg()
    for i in range(args.rounds):
        names = list(cases)
        shift = (i // 2) % len(names)
        order = names[shift:] + names[:shift]
        if i % 2:
            order.reverse()
        result["order"].append(order)
        for k in order:
            # PHP's count includes its first untimed request. Both peers add one.
            trace, wall = quote(k, args.requests + int(k not in peers), PHPC_BENCH="1")
            if not re.fullmatch(rb"[1-9]\d*\n", trace):
                raise ValueError(f"{k} timing {trace[:200]!r}")
            result["samples"][k].append(dict(wall_ns=wall, warm_ns=int(trace)))
    result["load_end"] = os.getloadavg()
    for k, samples in result["samples"].items():
        times = [s["warm_ns"] / args.requests for s in samples]
        result["stats"][k] = dict(request_ns=summary(times), requests_per_second=1e9/statistics.mean(times))
    for i in range(args.phase_rounds):
        for k in (list(php) if i % 2 == 0 else list(reversed(php))):
            prefix, app = php[k]
            out, trace, _ = launch(prefix + [HERE / "profile.php", app, str(args.requests)], tmp, envs[k])
            phases = json.loads(out)
            if trace or set(phases) != {"create", "handle", "terminate"}:
                raise ValueError(f"invalid profile for {k}: {trace[:200]!r}")
            result["phase_ns"].setdefault(k, []).append({p: v/args.requests for p, v in phases.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stock", "control", "di", "vm", "vm-di", "http", "vm-http", "go", "rust"):
        parser.add_argument("--"+name, type=lambda s: Path(s).resolve(), required=name in ("stock", "control"))
    parser.add_argument("--rounds", default=20, type=int)
    parser.add_argument("--requests", default=1000, type=int)
    parser.add_argument("--phase-rounds", default=6, type=int)
    args = parser.parse_args()
    if min(args.rounds, args.requests) < 1 or args.phase_rounds < 0:
        parser.error("request and round counts must be positive, phase rounds can be zero")
    report = dict(requests=args.requests, rounds=args.rounds, order=[], samples={}, stats={},
                  phase_ns={}, vm_loads={}, failed=True, cpus=os.cpu_count())
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args, Path(tmp).resolve(), report)
        report["failed"] = False
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    print(json.dumps(report, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    raise SystemExit(main())

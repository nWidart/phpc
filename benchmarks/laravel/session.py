"""Profile full warm GET /quote sessions on a reusable --laravel-http build.

python3 benchmarks/laravel/session.py /path/to/http --rounds 6 --requests 1000

Fresh sends no cookies. Returning alternates two clients, replaying both
encrypted cookies from each client's last response. Each process has private
Laravel state and a new array backend. The normal 2/100 lottery scans a growing
store for fresh clients and only two sessions for returning clients.
"""
import argparse
import base64
import collections
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from compare import HERE, NATIVE, summary

PHASES = {"create", "handle", "terminate", "flush", "total", "get_session", "start_session",
          "gc", "store_url", "session_cookie", "cookie_expiry", "save_session",
          "decrypt_cookies", "encrypt_cookies"}


def run(build, state, requests, case, trace=False):
    env = dict(PATH=os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false", LOG_CHANNEL="stderr",
               TMPDIR=str(state.parent), PHPC_STATE_DIR=str(state),
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode())
    if trace:
        env.update(PHPC_TRACE="1", PHPC_HTTP_TRACE="1", PHPC_DI_TRACE="1")
    cmd = ["php", "-n", "-d", "zend.exception_ignore_args=1", "-d", f"extension={build}/native.so",
           HERE / "session.php", build / "app", str(requests), case]
    # Do not echo child output on errors. Framework diagnostics can contain secrets.
    proc = subprocess.run(cmd, cwd=state.parent, env=env, capture_output=True, timeout=120)
    if proc.returncode:
        raise ValueError(f"{case} PHP diagnostic exited {proc.returncode}")
    if trace:
        # Cold dispatch uses PHP. The explicit stack check adds one native sort.
        count = requests + 4
        if (proc.stderr.count(NATIVE) != count
                or proc.stderr.count(b"phpc_http native 7\n") != 2 * count
                or b"phpc_di instance request\n" not in proc.stderr
                or b"phpc_di construct App\\Services\\Pricing\n" not in proc.stderr):
            raise ValueError("Missing native quote, HTTP or DI proof")
    elif proc.stderr:
        raise ValueError(f"Unexpected stderr in {case}")

    data = json.loads(proc.stdout)
    samples = data["samples"]
    if len(samples) != requests:
        raise ValueError("Incorrect request count")
    for row in samples:
        if (row.keys() != PHASES | {"sweep"} or type(row["sweep"]) is not bool
                or any(type(row[p]) is not int or row[p] < 0 for p in PHASES)):
            raise ValueError("Invalid session timings")
    return data


def bench(args, tmp, result):
    builds = {"": args.build.resolve()}
    if args.compare:
        builds["compare_"] = args.compare.resolve()
    cases = ["fresh", "returning"]
    for prefix, build in builds.items():
        for case in cases:
            data = run(build, tmp / f"trace-{prefix}{case}", 2, case, trace=True)
            result.update(php=data["php"], laravel=data["laravel"])

    samples = {prefix + case: collections.defaultdict(list) for case in cases for prefix in builds}
    result["load_start"] = os.getloadavg()
    for i in range(args.rounds):
        order = [(prefix, case) for case in cases for prefix in builds]
        if i % 2:
            order.reverse()
        result["order"].append([prefix + case for prefix, case in order])
        for prefix, pattern in order:
            case = prefix + pattern
            rows = run(builds[prefix], tmp / f"{i}-{case}", args.requests, pattern)["samples"]
            for row in rows:
                row["startup"] = row["get_session"] + row["start_session"]
                gc_case = "gc_sweep" if row.pop("sweep") else "gc_miss"
                samples[case][gc_case].append(row["gc"])
                for phase, ns in row.items():
                    samples[case][phase].append(ns)
            means = {phase: statistics.mean(r[phase] for r in rows) for phase in rows[0]}
            result["process_means_ns"].setdefault(case, []).append(means)
    result["load_end"] = os.getloadavg()
    for case, phases in samples.items():
        result["requests_ns"][case] = {
            phase: dict(count=len(values), mean=statistics.mean(values), **summary(values))
            for phase, values in phases.items()
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--compare", type=Path, help="alternate with this second reusable build")
    parser.add_argument("--rounds", default=6, type=int)
    parser.add_argument("--requests", default=1000, type=int)
    args = parser.parse_args()
    if min(args.rounds, args.requests) < 1:
        parser.error("positive round and request counts required")
    result = dict(failed=True, rounds=args.rounds, requests=args.requests, warmup=4,
                  cpus=os.cpu_count(), order=[], process_means_ns={}, requests_ns={},
                  units="Individual request ns pooled across rounds. Total includes create, handle, "
                        "terminate and flush. Other phases are inside handle. Startup combines "
                        "get_session and start_session. Cookie expiry is inside "
                        "session_cookie. Encrypt/decrypt cover both cookies when present. GC sweep "
                        "and miss split gc by lottery outcome. Instrumented, excludes validation.")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args, Path(tmp).resolve(), result)
        result["failed"] = False
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    print(json.dumps(result, indent=2))
    return int(result["failed"])


if __name__ == "__main__":
    raise SystemExit(main())

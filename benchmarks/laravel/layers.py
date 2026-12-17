"""Diagnose warm GET /quote web middleware costs on a reusable Laravel DI build.

Run python3 benchmarks/laravel/layers.py /path/to/di > layers.json
Only full is the default web route. Other cases deliberately change behavior
in disposable processes. Never deploy these omissions or plaintext cookies.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from compare import HERE, NATIVE, launch, summary

CASES = {
    "full": "Default web group, array session, encrypted session and XSRF cookies.",
    "plaintext": "Exempt both cookies from encryption, retaining EncryptCookies.",
    "no-encryption": "Remove EncryptCookies entirely, leaving both cookies in plaintext.",
    "no-queue": "Skip attaching queued cookies. This route queues none.",
    "no-errors": "Do not share session errors with views.",
    "no-xsrf-cookie": "Origin-only forgery mode suppresses XSRF-TOKEN and changes unsafe-method policy.",
    "no-forgery": "Remove forgery protection and XSRF-TOKEN.",
    "no-bindings": "Skip route model substitution. This route has no parameters.",
    "no-session-family": "Remove session, view error sharing and forgery protection. Neither cookie is sent.",
    "session-only": "Only StartSession in web. Plaintext session cookie, no XSRF cookie.",
    "session-core": "Only a StartSession subclass in web. Save the session but emit no cookies.",
    "no-web": "Empty web group. Globals and QuoteCurrency still run.",
}

# Compare within each round. The two session-only cases have identical
# dependencies and neither runs cookie encryption or view/forgery middleware.
PAIRS = [
    ("full", "no-web"),
    ("full", "no-session-family"),
    ("full", "no-encryption"),
    ("full", "plaintext"),
    ("plaintext", "no-encryption"),
    ("full", "no-xsrf-cookie"),
    ("no-xsrf-cookie", "no-forgery"),
    ("full", "no-forgery"),
    ("full", "no-queue"),
    ("full", "no-errors"),
    ("full", "no-bindings"),
    ("session-only", "session-core"),
    ("session-core", "no-web"),
    ("session-only", "no-web"),
]


def round_order(i):
    # Even-sized Williams design: each consecutive pair reverses order.
    # A cycle places each case in each position and after every other case once.
    names = list(CASES)
    offsets = [j // 2 if j % 2 == 0 else -(j + 1) // 2 for j in range(len(names))]
    order = [names[(i // 2 + offset) % len(names)] for offset in offsets]
    return order[::-1] if i % 2 else order


def stats(rows):
    return {phase: summary([row[phase] for row in rows]) for phase in rows[0]}


def bench(args, tmp, result):
    root = args.build.resolve()
    cmd = ["php", "-n", "-d", f"extension={root}/native.so", HERE / "layers.php", root / "app"]
    env = dict(PATH=os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false", LOG_CHANNEL="stderr",
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(), TMPDIR=str(tmp))
    _, trace, _ = launch(cmd + ["2", "full"], tmp, env, PHPC_STATE_DIR=str(tmp / "preflight"),
                         PHPC_TRACE="1", PHPC_DI_TRACE="1")
    if (trace.count(NATIVE) != 3 or b"phpc_di instance request\n" not in trace
            or b"phpc_di construct App\\Services\\Pricing\n" not in trace):
        raise ValueError("Missing reusable native or Laravel DI trace")

    samples = result["samples_ns"]
    result["load_start"] = os.getloadavg()
    for i in range(args.rounds):
        order = round_order(i)
        result["order"].append(order)
        for mode in order:
            result["running"] = dict(round=i + 1, case=mode)
            out, trace, _ = launch(cmd + [str(args.requests), mode], tmp, env,
                                   PHPC_STATE_DIR=str(tmp / f"{i}-{mode}"))
            if trace:
                raise ValueError(f"Unexpected stderr: {trace[:300]!r}")
            observed = json.loads(out)
            times = observed.pop("phase_ns")
            if set(times) != {"create", "handle", "terminate"} or min(times.values()) <= 0:
                raise ValueError(f"Invalid phase totals: {times}")
            if observed != result["verified"].setdefault(mode, observed):
                raise ValueError(f"Inconsistent case metadata: {observed}")
            sample = {name: ns / args.requests for name, ns in times.items()}
            sample["total"] = sum(sample.values())
            samples.setdefault(mode, []).append(sample)
    result["load_end"] = os.getloadavg()
    del result["running"]
    result["stats_ns"] = {mode: stats(rows) for mode, rows in samples.items()}
    for left, right in PAIRS:
        deltas = [{phase: a[phase] - b[phase] for phase in a}
                  for a, b in zip(samples[left], samples[right])]
        result["paired_ns"].append(dict(left=left, right=right, stats=stats(deltas),
                                        positive_rounds=sum(d["total"] > 0 for d in deltas)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="directory from build --composer --laravel-di")
    parser.add_argument("--rounds", default=len(CASES), type=int,
                        help="use multiples of 12 for complete position and predecessor balance")
    parser.add_argument("--requests", default=1000, type=int)
    args = parser.parse_args()
    if min(args.rounds, args.requests) < 1:
        parser.error("positive round and request counts required")
    result = dict(failed=True, rounds=args.rounds, requests=args.requests, warmup=1, cpus=os.cpu_count(),
                  cases=CASES, verified={}, order=[], samples_ns={}, paired_ns=[],
                  units="ns/request, percentiles of process means. Paired values are left minus right "
                        "in the same round. Effects overlap and need not add.")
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

"""Compare two trusted macOS --composer-vm builds before and after archive changes."""
import argparse
import base64
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from frameworks import CASES, ENTRIES, TRACES, run
from startup import SANDBOX, environment, prove_vm, stock_outputs

VARIANTS = ("before", "after")
PHASES = ("runtime", "application", "child", "pre_child")
ERRORS = (ValueError, OSError, subprocess.SubprocessError)


def cache_sizes(root):
    # Count logical bytes once per regular file across the shared workload caches.
    def count(directory, totals):
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    count(entry.path, totals)
                elif entry.is_file(follow_symlinks=False):
                    totals["files"] += 1
                    totals["bytes"] += entry.stat(follow_symlinks=False).st_size

    sizes = {}
    for path in root.iterdir():
        if path.name.startswith("phpc-") and not path.is_symlink() and path.is_dir():
            kind = path.name.split("-", 2)[1]
            count(path, sizes.setdefault(kind, dict(files=0, bytes=0)))
    return sizes


def phases(cmd, cwd, env, expected):
    proc = subprocess.run(cmd, cwd=cwd, env=dict(env, PHPC_STARTUP_TRACE="1"),
                          capture_output=True, timeout=120)
    match = re.fullmatch(rb"phpc_startup runtime_us=(\d+) application_us=(\d+) child_us=(\d+)\n",
                         proc.stderr)
    if proc.returncode or proc.stdout != expected or not match:
        raise ValueError(f"exit {proc.returncode}: {proc.stdout[:200]!r} {proc.stderr[:300]!r}")
    fields = dict(zip(PHASES[:3], map(int, match.groups())))
    # Runtime verification now overlaps project and module checks. Sum the
    # contiguous intervals per sample before computing the percentiles.
    fields["pre_child"] = fields["runtime"] + fields["application"]
    return fields


def stats(samples):
    return dict(p50=statistics.median(samples),
                p95=sorted(samples)[math.ceil(len(samples) * .95) - 1], max=max(samples))


def bench(dirs, tmp, report):
    for variant, directory in dirs.items():
        report["executable_bytes"][variant] = {
            name: (directory / name).stat().st_size for name in ENTRIES
        }
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    outputs = stock_outputs(key)
    envs = {v: environment(tmp / v, key) for v in VARIANTS}

    def launches(order):
        for case, name in CASES.items():
            for v in order:
                yield v, case, [dirs[v] / name, case]

    # Blade reuses the HTTP cache populated by JSON. Warm both builds before VM proof.
    for v, case, cmd in launches(VARIANTS):
        try:
            wall, _ = run(SANDBOX + cmd, tmp, dict(envs[v], PHPC_TRACE="1"),
                          outputs[case], TRACES[case])
            report["first_sandboxed_ns"][v][case] = wall
        except ERRORS as error:
            report["failures"].append(f"sandbox {v} {case}: {error}")
    if report["failures"]:
        return

    for v, case, cmd in launches(VARIANTS):
        proof = report["vm_proof"][v][case] = {}
        try:
            prove_vm(cmd, tmp, envs[v], outputs[case], proof)
        except ERRORS as error:
            report["failures"].append(f"VM proof {v} {case}: {error}")
    if report["failures"]:
        return

    # Keep matched launches adjacent and instrument only the separate phase rounds.
    report["load_start"] = os.getloadavg()
    for mode, rounds in (("wall", report["rounds"]), ("phase", report["phase_rounds"])):
        for index in range(rounds):
            order = VARIANTS[::-1] if index % 2 else VARIANTS
            report["order"][mode].append(order)
            for v, case, cmd in launches(order):
                try:
                    if mode == "wall":
                        wall, _ = run(cmd, tmp, envs[v], outputs[case])
                        report["samples_ns"][v][case].append(wall)
                    else:
                        for field, value in phases(cmd, tmp, envs[v], outputs[case]).items():
                            report["phases_us"][v][case][field].append(value)
                except ERRORS as error:
                    report["failures"].append(f"{mode} round {index + 1} {v} {case}: {error}")
        report[f"load_{mode}_end"] = os.getloadavg()

    for v in VARIANTS:
        report["cache"][v] = cache_sizes(Path(envs[v]["TMPDIR"]))
        for case in CASES:
            samples = report["samples_ns"][v][case]
            if len(samples) == report["rounds"]:
                report["stats_ns"][v][case] = stats(samples)
            fields = report["phases_us"][v][case]
            if report["phase_rounds"] and len(fields["runtime"]) == report["phase_rounds"]:
                report["phase_stats_us"][v][case] = {k: stats(s) for k, s in fields.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for variant in VARIANTS:
        parser.add_argument(variant, type=Path, help="directory containing console, artisan and http")
    parser.add_argument("--rounds", default=20, type=int)
    parser.add_argument("--phase-rounds", default=12, type=int)
    args = parser.parse_args()
    if args.rounds < 1 or args.phase_rounds < 0:
        parser.error("--rounds must be positive and --phase-rounds nonnegative")
    dirs = {v: getattr(args, v).resolve() for v in VARIANTS}
    report = dict(rounds=args.rounds, phase_rounds=args.phase_rounds, logical_cpus=os.cpu_count(),
                  load_before=os.getloadavg(), directories={v: str(d) for v, d in dirs.items()},
                  order=dict(wall=[], phase=[]), failures=[], failed=True,
                  samples_ns={v: {c: [] for c in CASES} for v in VARIANTS},
                  phases_us={v: {c: {p: [] for p in PHASES} for c in CASES} for v in VARIANTS})
    for field in ("executable_bytes", "cache", "first_sandboxed_ns", "vm_proof",
                  "stats_ns", "phase_stats_us"):
        report[field] = {v: {} for v in VARIANTS}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(dirs, Path(tmp).resolve(), report)
        report["failed"] = bool(report["failures"])
    except ERRORS as error:
        report["failures"].append(str(error))
    print(json.dumps(report, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())

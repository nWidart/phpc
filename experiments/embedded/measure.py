"""Compare two trusted source-free builds of the same Laravel request fixture."""
import argparse
import base64
import json
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))
from frameworks import EXPECTED, TRACES, run
from startup import environment, prove_vm


def measure(apps, root, report):
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    envs = {name: environment(root / name, key) for name in apps}
    for case in ("json", "blade"):
        rows = report[case] = {}
        for name, app in apps.items():
            row = rows[name] = {"samples_ns": [], "proof": {}}
            # Separate the first launch. Blade inherits JSON's cache and state.
            row["first_ns"], _ = run([app, case], root, dict(envs[name], PHPC_TRACE="1"),
                                     EXPECTED[case], TRACES[case])
            prove_vm([app, case], root, envs[name], EXPECTED[case], row["proof"])
        order = list(apps)
        for _ in range(report["rounds"]):
            for name in order:
                elapsed, _ = run([apps[name], case], root, envs[name], EXPECTED[case])
                rows[name]["samples_ns"].append(elapsed)
            order.reverse()
        for row in rows.values():
            values = sorted(row["samples_ns"])
            row.update(median_ns=statistics.median(values), max_ns=values[-1],
                       p95_ns=values[math.ceil(0.95 * len(values)) - 1])
    for name in apps:
        cache = Path(envs[name]["TMPDIR"])
        report[name]["cache_bytes"] = sum(f.stat().st_size for f in cache.rglob("*") if f.is_file())
        if name == "embedded" and any(cache.iterdir()):
            raise ValueError("unexpected embedded runtime cache")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("embedded", type=Path)
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()
    if args.rounds < 2 or args.rounds % 2:
        parser.error("use an even number of rounds >= 2")
    apps = {name: getattr(args, name).resolve(strict=True) for name in ("launcher", "embedded")}
    if apps["launcher"].samefile(apps["embedded"]):
        parser.error("provide separate builds")
    report = {name: {"path": str(app), "bytes": app.stat().st_size} for name, app in apps.items()}
    report.update(rounds=args.rounds, cpus=os.cpu_count(), load_start=os.getloadavg(), failures=[])
    try:
        with tempfile.TemporaryDirectory() as work:
            measure(apps, Path(work).resolve(), report)
    except Exception as error:
        report["failures"].append(str(error))
    report["load_end"] = os.getloadavg()
    print(json.dumps(report, indent=2))
    return int(bool(report["failures"]))


if __name__ == "__main__":
    sys.exit(main())

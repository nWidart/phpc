"""Paired warm integer foreach measurements, including a late numeric string."""
import argparse
import json
import os
from pathlib import Path
import statistics
import tempfile

import run


def measure(php, mode, build, size, replay, rounds):
    calls = max(2000, 1_000_000 // max(size, 4))
    total = 3 * size * (size + 1) // 2
    cmd = php + ["-d", f"phpc.count={size}", "-d", f"phpc.replay={int(replay)}"]
    cases = {
        "stock": (cmd, run.HERE / "reductions.php"),
        "hybrid": (cmd + ["-d", f"extension={build / 'native.so'}"], build / "main.php"),
    }
    for name, (cli, script) in cases.items():
        path = "fallback" if replay else "native"
        trace = f"phpc_native_0 {path}\n" if name == "hybrid" else ""
        run.warm(cli, script, mode, 1, 0, 1, trace, expected=total)

    def sample(cli, script):
        return run.warm(cli, script, mode, calls, 2, 1, expected=total * calls)

    rows = run.measure(cases, rounds, sample, calls, 1)
    result = dict(size=size, replay=replay, mode=mode, calls=calls, rows=rows)
    if not any(row["failures"] for row in rows.values()):
        paired = [(a - b) / calls for a, b in zip(rows["stock"]["samples_ns"],
                                                  rows["hybrid"]["samples_ns"])]
        result.update(paired_saved_ns_per_call=statistics.median(paired),
                      wins=sum(delta > 0 for delta in paired))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", default=20, type=int)
    parser.add_argument("--mode", choices=["plain", "opcache", "jit"], default="plain")
    args = parser.parse_args()
    if args.rounds < 2 or args.rounds % 2:
        parser.error("use an even number of rounds, at least two")
    phpc, _ = run.release()
    php = run.modes()[args.mode]
    version = run.invoke(php + ["-r", "echo PHP_VERSION;"])[0].decode()
    with tempfile.TemporaryDirectory() as work:
        build = Path(work) / "build"
        run.invoke([phpc, "build", run.HERE / "reductions.php", build])
        report = dict(php=version, rounds=args.rounds, cpu_count=os.cpu_count(),
                      load_start=os.getloadavg(), cases=[])
        for size, replay in [(1, False), (16, False), (1024, False), (1024, True)]:
            report["cases"].append(measure(php, args.mode, build, size, replay, args.rounds))
        report["load_end"] = os.getloadavg()
        print(json.dumps(report, indent=2))
        return int(any("wins" not in case for case in report["cases"]))


if __name__ == "__main__":
    raise SystemExit(main())

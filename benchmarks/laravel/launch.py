"""Pair cold and warm Laravel pool launches with private, initially empty caches."""
import argparse
import base64
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from pool import DRIVER, preflight


def launch(binary, name, args):
    with tempfile.TemporaryDirectory() as cache:
        env = dict(PATH="", TMPDIR=cache, PHPC_POOL_CACHE=cache, APP_ENV="testing",
                   APP_DEBUG="false", LOG_CHANNEL="stderr",
                   APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode())
        run = dict(build=name, load_start=os.getloadavg())
        for phase in ("cold", "warm"):
            result = subprocess.run(
                [args.driver, binary, "returning", str(args.workers), "2", "0", "20", "1"],
                env=env, capture_output=True, timeout=90,
            )
            if result.returncode or result.stderr:
                raise RuntimeError(f"{name} {phase} failed: {result.stderr[:300]!r}")
            row = json.loads(result.stdout)
            if row["requests"] != 20 * args.workers:
                raise RuntimeError("incomplete worker run")
            run[phase + "_ns"] = row["startup_and_warm_ns"]
        # Trace after timing so the first process really starts with an empty cache.
        run["proof"] = preflight(binary, env)
        run["load_end"] = os.getloadavg()
        return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--workers", type=int, default=8, choices=range(1, 33))
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--driver", type=Path, default=DRIVER)
    args = parser.parse_args()
    if args.rounds < 2 or args.rounds % 2:
        parser.error("use an even number of rounds, at least two")
    builds = [("baseline", args.baseline.resolve(strict=True)),
              ("candidate", args.candidate.resolve(strict=True))]
    runs = []
    for i in range(args.rounds):
        runs.append({name: launch(path, name, args) for name, path in builds[::(-1)**i]})
    summary = {}
    for key in ("cold_ns", "warm_ns"):
        diffs = [pair["baseline"][key] - pair["candidate"][key] for pair in runs]
        summary[key] = dict(
            baseline_median=statistics.median(p["baseline"][key] for p in runs),
            candidate_median=statistics.median(p["candidate"][key] for p in runs),
            median_saved=statistics.median(diffs),
            candidate_wins=sum(d > 0 for d in diffs),
        )
    print(json.dumps(dict(workers=args.workers, summary=summary, pairs=runs, failures=0)))


if __name__ == "__main__":
    main()

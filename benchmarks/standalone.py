"""Measure standalone demo startup with empty and reused extraction directories."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent


def measure(command, scratch, expected):
    env = {"PATH": "", "TMPDIR": str(scratch)}
    start = time.perf_counter_ns()
    run = subprocess.run(command, env=env, capture_output=True, timeout=60)
    duration = (time.perf_counter_ns() - start) / 1e6
    if run.returncode or run.stderr or run.stdout != expected:
        raise SystemExit(f"Unexpected result: {run}")
    return duration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo", type=Path, help="standalone build of examples/demo.php")
    parser.add_argument("--previous", type=Path, help="optional previous build for comparison")
    args = parser.parse_args()
    php = shutil.which("php")
    if not php:
        parser.error("stock php is required for the comparison")
    stock = [php, "-n", HERE.parent / "examples/demo.php"]
    expected = subprocess.check_output(stock)
    commands = {"stock": stock, "standalone": [args.demo.resolve()]}
    if args.previous:
        commands["previous"] = [args.previous.resolve()]
    report = dict(load_before=os.getloadavg(), bytes=args.demo.stat().st_size)
    first = []
    times = {key: [] for key in commands}
    for _ in range(3):
        with tempfile.TemporaryDirectory() as tmp:
            first.append(measure(commands["standalone"], tmp, expected))
    with tempfile.TemporaryDirectory() as tmp:
        for command in commands.values():
            measure(command, tmp, expected)
        for i in range(20):
            for name in (commands if i % 2 == 0 else reversed(commands)):
                times[name].append(measure(commands[name], tmp, expected))
    report.update(empty_cache_ms=first, load_after=os.getloadavg(), reused_cache={})
    for key, samples in times.items():
        report["reused_cache"][key] = dict(median_ms=statistics.median(samples),
            p95_ms=sorted(samples)[18], max_ms=max(samples), samples_ms=samples)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

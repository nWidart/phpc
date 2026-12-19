"""Compare packaged checkout CLIs from an empty working directory."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import time

FIXTURE = Path(__file__).resolve().parents[1] / "examples/checkout"


def run(command, scratch, data, expected):
    env = {"PATH": "", "TMPDIR": str(scratch), "HOME": str(scratch)}
    start = time.perf_counter_ns()
    result = subprocess.run(command, cwd=scratch, env=env, input=data,
                            capture_output=True, timeout=90)
    ms = (time.perf_counter_ns() - start) / 1e6
    if result.returncode or result.stderr or result.stdout != expected:
        raise SystemExit(f"{command} failed or output differed: {result.returncode} "
                         f"{result.stderr[:500]!r} {result.stdout[:100]!r}")
    return ms


def measure(commands, data, expected, rounds, fresh=False):
    samples = {name: [] for name in commands}
    names = list(commands)
    with tempfile.TemporaryDirectory() as tmp:
        dirs = {name: Path(tmp) / name for name in names}
        for name, command in commands.items():
            dirs[name].mkdir()
            run(command, dirs[name], data, expected)
        if "embedded" in dirs and any(dirs["embedded"].iterdir()):
            raise SystemExit("Embedded checkout left files in its working directory")
        extracted = list(dirs["frankenphp"].glob("frankenphp_*/checkout.php"))
        if len(extracted) != 1 or extracted[0].read_bytes() != (FIXTURE / "checkout.php").read_bytes():
            raise SystemExit("Expected the embedded checkout fixture in TMPDIR")
        for i in range(rounds):
            offset = i % len(names)
            for name in names[offset:] + names[:offset]:
                scratch = dirs[name]
                if fresh:
                    scratch = scratch / str(i)
                    scratch.mkdir()
                samples[name].append(run(commands[name], scratch, data, expected))
                if fresh:
                    shutil.rmtree(scratch)
        return {name: dict(median_ms=statistics.median(values),
                           p95_ms=sorted(values)[math.ceil(.95 * rounds) - 1],
                           max_ms=max(values), samples_ms=values)
                for name, values in samples.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hybrid", type=Path)
    parser.add_argument("frankenphp", type=Path)
    parser.add_argument("--embedded", type=Path, help="checkout built with --embedded")
    parser.add_argument("--previous", type=Path, help="previous extracting launcher")
    parser.add_argument("--rounds", type=int, default=24)
    args = parser.parse_args()
    php = shutil.which("php")
    if not php or args.rounds < 1:
        parser.error("requires PHP on PATH and positive rounds")
    stock = [php, "-n", FIXTURE / "checkout.php"]
    packages = {"hybrid": [args.hybrid.resolve()],
                "frankenphp": [args.frankenphp.resolve(), "php-cli", "checkout.php"]}
    if args.embedded:
        packages["embedded"] = [args.embedded.resolve()]
    if args.previous:
        packages["previous"] = [args.previous.resolve()]
    commands = {**packages, "stock": stock}
    single = (FIXTURE / "order.json").read_bytes()
    batch = ((FIXTURE / "orders.ndjson").read_bytes().rstrip(b"\n") + b"\n") * 50000
    buffered = {k: cmd + ["--batch", "--buffered"] for k, cmd in commands.items()}
    expected = subprocess.check_output(buffered["stock"], input=batch)
    if expected.count(b"\n") != batch.count(b"\n"):
        raise SystemExit("Unexpected reference record count")
    one = b'{"total_cents":5359}\n'
    report = dict(load_before=os.getloadavg(), records=batch.count(b"\n"),
                  bytes={k: cmd[0].stat().st_size for k, cmd in packages.items()},
                  empty=measure(packages, single, one, args.rounds, fresh=True),
                  reused=measure(commands, single, one, args.rounds),
                  batch=measure(buffered, batch, expected, args.rounds),
                  load_after=os.getloadavg())
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

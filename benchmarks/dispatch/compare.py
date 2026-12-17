"""Measure the warm cost of dispatch for the arithmetic fixture."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run as baseline


def prepare(tmp, cmd):
    source = baseline.HERE / "arithmetic.php"
    dest = tmp / "build"
    phpc, _ = baseline.release()
    baseline.invoke([phpc, "build", source, dest])
    wrappers = dest / "main.php"
    names = dict(re.findall(r"^function (\w+)\(.*return\s+(\\\w+\\\w+)\(",
                            wrappers.read_text(), re.MULTILINE))
    if names.keys() != {"add", "multiply"} or len(set(names.values())) != 2:
        raise ValueError(f"unexpected wrapper helpers: {names}")

    # Emit literal calls, so helper lookup never adds a variable call to the loop.
    original = source.read_text()
    expr = "add($sum, multiply($i & 255, 3))"
    if original.count(expr) != 1:
        raise ValueError("arithmetic loop changed")
    direct = tmp / "direct.php"
    inline = tmp / "inline.php"
    direct.write_text(original.replace(expr, f"{names['add']}($sum, {names['multiply']}($i & 255, 3))"))
    inline.write_text(original.replace(expr, "$sum + ($i & 255) * 3"))
    native = cmd + ["-d", f"extension={dest / 'native.so'}"]
    return names, {
        "inline": (cmd, inline), "php": (cmd, source),
        "wrappers": (native, wrappers), "direct": (native, direct),
    }


def benchmark(tmp, args, report):
    cmd = baseline.modes()[args.mode]
    names, cases = prepare(tmp, cmd)
    trace = "".join(names[op].split("\\")[-1] + " native\n" for op in ("multiply", "add"))
    report.update(command=cmd, helpers=names, preflight={})
    for name, (cli, script) in cases.items():
        expected = trace if name in ("wrappers", "direct") else ""
        baseline.warm(cli, script, args.mode, 1, 0, 1, expected)
        baseline.warm(cli, script, args.mode, args.iterations, 0, 1)
        report["preflight"][name] = {"trace": expected, "checksums_ok": True}

    def sample(cli, script):
        return baseline.warm(cli, script, args.mode, args.iterations, args.warmups, args.samples)

    rows = baseline.measure(cases, args.rounds, sample, args.iterations, args.samples)
    report["cases"] = rows
    for row in rows.values():
        if row["samples_ns"]:
            row["median_ns_per_iteration"] = statistics.median(row["samples_ns"]) / args.iterations
            row["p95_ns_per_iteration"] = row["p95_ns"] / args.iterations
    return any(row["failures"] for row in rows.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["plain", "opcache", "jit"], default="plain")
    for option, default in dict(rounds=4, warmups=3, samples=10, iterations=200000).items():
        parser.add_argument("--" + option, type=int, default=default, help=f"default {default}")
    args = parser.parse_args()
    if min(args.rounds, args.warmups, args.samples, args.iterations) < 1:
        parser.error("all counts must be positive")

    report = dict(settings=vars(args), platform=platform.platform(), cpus=os.cpu_count(),
                  load_before=os.getloadavg(), failed=True)
    try:
        report["php"] = baseline.invoke(baseline.PHP + ["-v"])[0].decode().strip()
        with tempfile.TemporaryDirectory() as tmp:
            report["failed"] = benchmark(Path(tmp), args, report)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())

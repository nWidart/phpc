"""Balanced comparisons of Zend, the original getter wrapper and method inlining."""
import argparse
from itertools import permutations
import json
import math
import os
import statistics
import subprocess
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent

CASES = ["rate", "line", "pair", 0, 1, 16, 128]
EXPECTED = {"rate": 7, "line": 17, "pair": 41}
EXPECTED.update({n: sum(7 * (i & 15) + 3 for i in range(n)) for n in CASES[3:]})


def run(argv, **variables):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PHPC_")}
    p = subprocess.run(argv, capture_output=True, timeout=120, env={**env, **variables})
    if p.returncode:
        raise RuntimeError(f"{argv} exited {p.returncode}: {p.stderr[-500:]!r}")
    return p


def check_clean(p):
    if p.stderr:
        raise ValueError(f"unexpected diagnostics: {p.stderr[:500]!r}")
    return p.stdout


def extensions(*modules):
    return ["php", "-n", *(arg for module in modules for arg in ("-d", f"extension={module}"))]


def stats(values):
    return dict(median=statistics.median(values), p95=sorted(values)[math.ceil(.95 * len(values)) - 1],
                maximum=max(values), samples=values)


def sample(command, calls, traces=b""):
    result = run([*command, str(calls)], **({"PHPC_TRACE": "1"} if traces else {}))
    if result.stderr != traces:
        raise ValueError(f"unexpected diagnostics: {result.stderr[:200]!r}")
    rows = json.loads(result.stdout)
    if [row[0] for row in rows] != CASES:
        raise ValueError("unexpected workload")
    values = {}
    for case, checksum, elapsed in rows:
        if checksum != EXPECTED[case] * calls or elapsed <= 0:
            raise ValueError(f"invalid checksum or timer for {case}")
        values[str(case)] = elapsed / calls
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    parser.add_argument("--rounds", type=int, default=30)
    parser.add_argument("--calls", type=int, default=20000)
    args = parser.parse_args()
    if args.rounds < 6 or args.rounds % 6 or args.calls < 2:
        parser.error("use a positive multiple of six rounds and at least two calls")
    source = HERE / "method_calls.php"
    report = dict(php=check_clean(run(["php", "-n", "-r", "echo PHP_VERSION;"])).decode(),
                  calls=args.calls, rounds=args.rounds, ns_per_call={})
    with tempfile.TemporaryDirectory() as tmp:
        commands = {"php": [*extensions(), source]}
        for name, compiler in [("reference", args.reference), ("candidate", args.phpc)]:
            out = Path(tmp).resolve() / name
            check_clean(run([compiler, "build", source, out]))
            commands[name] = [*extensions(out / "native.so"), out / "main.php"]
        sample(commands["php"], 1)
        # One getter dispatch per use vs a single entry per pair or loop.
        sample(commands["reference"], 1, b"phpc_native_0 native\n" * (4 + sum(CASES[3:])))
        sample(commands["candidate"], 1, b"phpc_native_0 native\n" + b"phpc_native_1 native\n" * 4)
        samples = {name: [] for name in commands}
        report["load_before"] = os.getloadavg()
        for order in list(permutations(commands)) * (args.rounds // 6):
            for name in order:
                samples[name].append(sample(commands[name], args.calls))
        report["load_after"] = os.getloadavg()
        for case in samples["php"][0]:
            data = {name: [r[case] for r in rows] for name, rows in samples.items()}
            row = {name: stats(values) for name, values in data.items()}
            for base in ["php", "reference"]:
                saved = [a - b for a, b in zip(data[base], data["candidate"])]
                row["vs_" + base] = dict(saved=stats(saved), wins=sum(v > 0 for v in saved))
            report["ns_per_call"][case] = row
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

"""Balanced comparisons of Zend and two compiler entry policies."""
import argparse
import hashlib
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
EXPECTED = {"rate": 7, "direct": 17, "line": 17, "pair": 41}
STATIC_CASES = ["line", "single", "plain", 0, 1, 2, 4, 16, 128]
# Case order is the fixture's invocation order. Resolve IDs from inspect,
# then verify the exact trace rather than inferring dispatch from timings.
SCALAR_CASES = {
    "bytes": ("remainingBytes", 128 - 3),
    "length": ("length", 128),
    "remaining": ("Limits::remaining", 256 - 128),
    "instance": ("Limits::scale", 2 * 7),
    "static": ("Limits::price", 2 * 7 + 3),
    "byte": ("firstByte", 65),
    "two": ("twoBytes", 65 + 0),
    "three": ("threeBytes", 65 + 0 + 65),
    "divide": ("halve", 17 // 2),
    "masked": ("masked", (24 * 7 + 3) & 127),
    "fee": ("fee", ((24 * 7 + 3) & 127) + 1),
    "pair": ("pair", (128 - 3) + (128 - 5)),
    "batch": ("batch", sum(128 - i for i in range(64))),
}
EXPECTED.update(single=17, plain=0)
EXPECTED.update({n: sum(7 * (i & 15) + 3 for i in range(n)) for n in STATIC_CASES[3:]})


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


def sample(command, calls, traces=b"", *, cases=CASES, expected=EXPECTED):
    result = run([*command, str(calls)], **({"PHPC_TRACE": "1"} if traces else {}))
    if result.stderr != traces:
        raise ValueError(f"unexpected diagnostics: {result.stderr[:200]!r}")
    rows = json.loads(result.stdout)
    if [row[0] for row in rows] != cases:
        raise ValueError("unexpected workload")
    values = {}
    for case, checksum, elapsed in rows:
        if checksum != expected[case] * calls or elapsed <= 0:
            raise ValueError(f"invalid checksum or timer for {case}")
        values[str(case)] = elapsed / calls
    return values


def scalar_trace(compiler, source, name):
    plan = json.loads(check_clean(run([compiler, "inspect", source], PHPC_COST_MODEL="1")))
    ids = {row["function"]: row["trace"] for row in plan}
    functions = [fn for fn, _ in SCALAR_CASES.values()]
    wanted = functions if name == "reference" else ["threeBytes", "halve", "pair", "batch"]
    if len(plan) != len(wanted) or set(ids) != set(wanted):
        raise ValueError(f"{name}: unexpected scalar selection {ids}")
    return "".join(f"{ids[fn]} native\n" for fn in functions if fn in ids).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scalar", action="store_true", help="compare two scalar cost models")
    mode.add_argument("--static", action="store_true", help="compare cross-class static calls")
    mode.add_argument("--free", action="store_true", help="compare free functions with PHPC_COST_MODEL=1")
    parser.add_argument("--rounds", type=int, default=30)
    parser.add_argument("--calls", type=int, default=20000)
    args = parser.parse_args()
    if args.rounds < 6 or args.rounds % 6 or args.calls < 2:
        parser.error("use a positive multiple of six rounds and at least two calls")
    source = HERE / ("free_calls.php" if args.free else "method_calls.php")
    cases = CASES
    expected = EXPECTED
    if args.scalar:
        source = HERE / "scalar_calls.php"
        cases = list(SCALAR_CASES)
        expected = {key: value for key, (_, value) in SCALAR_CASES.items()}
    elif args.static:
        source = HERE / "static_calls.php"
        cases = STATIC_CASES
    elif args.free:
        cases = ["rate", "direct", *CASES[1:]]
    report = dict(php=check_clean(run(["php", "-n", "-r", "echo PHP_VERSION;"])).decode(),
                  fixture=source.name, calls=args.calls, rounds=args.rounds, ns_per_call={})
    with tempfile.TemporaryDirectory() as tmp:
        if args.scalar:
            report["sha256"] = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in
                                [("reference", args.reference), ("candidate", args.phpc), ("fixture", source)]}
        commands = {"php": [*extensions(), source]}
        for name, compiler in [("reference", args.reference), ("candidate", args.phpc)]:
            out = Path(tmp).resolve() / name
            cost = args.scalar or (args.free and name == "candidate")
            options = {"PHPC_COST_MODEL": "1" if cost else "0"}
            check_clean(run([compiler, "build", source, out], **options))
            commands[name] = [*extensions(out / "native.so"), out / "main.php"]
        sample(commands["php"], 1, cases=cases, expected=expected)
        if args.scalar:
            for name, compiler in [("reference", args.reference), ("candidate", args.phpc)]:
                trace = scalar_trace(compiler, source, name)
                sample(commands[name], 1, trace, cases=cases, expected=expected)
        elif args.static:
            prefix = b"phpc_native_0 native\n" * 2 + b"phpc_native_1 native\n"
            sample(commands["reference"], 1, prefix + b"phpc_native_0 native\n" * sum(cases[3:]),
                   cases=cases)
            sample(commands["candidate"], 1, prefix + b"phpc_native_0 native\n"
                   + b"phpc_native_2 native\n" * len(cases[5:]),
                   cases=cases)
        elif args.free:
            sample(commands["reference"], 1, b"phpc_native_0 native\nphpc_native_1 native\n"
                   b"phpc_native_2 native\nphpc_native_3 native\n" + b"phpc_native_4 native\n" * 4,
                   cases=cases)
            sample(commands["candidate"], 1, b"phpc_native_0 native\nphpc_native_1 native\n"
                   + b"phpc_native_2 native\n" * 4, cases=cases)
        else:
            sample(commands["reference"], 1, b"phpc_native_0 native\n" * (4 + sum(CASES[3:])))
            sample(commands["candidate"], 1, b"phpc_native_0 native\n" + b"phpc_native_1 native\n" * 4)
        samples = {name: [] for name in commands}
        report["load_before"] = os.getloadavg()
        for order in list(permutations(commands)) * (args.rounds // 6):
            for name in order:
                samples[name].append(sample(commands[name], args.calls, cases=cases, expected=expected))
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

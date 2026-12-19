"""Measure checked property reads in a getter and a counted loop using php -n."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from measure import HERE, check_clean, extensions, run
from timings import stats


def sample(command, calls, traces=b""):
    result = run([*command, str(calls)], **({"PHPC_TRACE": "1"} if traces else {}))
    if result.stderr != traces:
        raise ValueError(f"unexpected diagnostics: {result.stderr[:200]!r}")
    rows = json.loads(result.stdout)
    if [row[0] for row in rows] != [-1, 1, 16, 128]:
        raise ValueError("unexpected workload")
    values = {}
    for count, checksum, elapsed in rows:
        wanted = 7 if count == -1 else sum((i & 15) * 7 + 3 for i in range(count))
        if checksum != wanted * calls or elapsed <= 0:
            raise ValueError(f"invalid checksum or timer for count {count}")
        values["getter" if count == -1 else str(count)] = elapsed / calls
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--calls", type=int, default=20000)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    args = parser.parse_args()
    if args.rounds < 1 or args.calls < 2:
        parser.error("use positive rounds and at least two calls")
    source = HERE / "properties.php"
    report = dict(php=check_clean(run(["php", "-n", "-r", "echo PHP_VERSION;"])).decode(),
                  calls=args.calls, rounds=args.rounds, ns_per_call={})
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve() / "pricing"
        check_clean(run([args.phpc, "build", source, base]))
        commands = {"php": [*extensions(), source],
                    "native": [*extensions(base / "native.so"), base / "main.php"]}
        sample(commands["php"], 1)
        sample(commands["native"], 1, b"phpc_native_0 native\n" + b"phpc_native_1 native\n" * 3)
        samples = {name: [] for name in commands}
        report["load_before"] = os.getloadavg()
        for i in range(args.rounds):
            for name in (reversed(commands) if i % 2 else commands):
                samples[name].append(sample(commands[name], args.calls))
        report["load_after"] = os.getloadavg()
        for case in samples["php"][0]:
            data = {name: [r[case] for r in rows] for name, rows in samples.items()}
            savings = [a-b for a, b in zip(data["php"], data["native"])]
            report["ns_per_call"][case] = dict(php=stats(data["php"]), native=stats(data["native"]),
                                                paired_saved=stats(savings), wins=sum(v > 0 for v in savings))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

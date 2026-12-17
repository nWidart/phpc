"""Compare stdin modes and metadata with three trusted reusable builds."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
import batch


def compare(tmp, args):
    env = os.environ.copy()
    env.pop("PHPC_TRACE", None)
    report = dict(orders=args.orders, rounds=args.rounds, load_before=os.getloadavg(),
                  cases={}, failed=False)
    for extra in (False, True):
        # Keep the older build as a late-replay control on plain metadata.
        payload, expected, _ = batch.fixture(args.orders, int(extra))
        cases = {}
        for mode in (["bulk"] if extra else ["file", "bulk", "pipe"]):
            data = batch.stage_input(mode, tmp / "orders.ndjson", payload)
            for name in (["old", "new"] if extra else ["old", "default_reader", "new"]):
                path = getattr(args, name).resolve(strict=True)
                cmd = ["php", "-n", "-d", f"extension={path / 'native.so'}",
                       path / "main.php", "--batch"]
                trace = batch.DECODE_TRACE
                if extra and name == "old":
                    trace = b"phpc_native_2 fallback\n" + batch.PRICING_TRACE.encode()
                batch.launch(cmd, env, data, expected, trace * args.orders)
                cases[f"{mode}_{name}"] = (cmd, env, data, expected)
        rows = batch.run.measure(cases, args.rounds, batch.launch, args.orders, 1)
        report["cases"]["metadata" if extra else "plain"] = rows
        report["failed"] |= any(row["failures"] for row in rows.values())
    report["load_after"] = os.getloadavg()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path, help="previous compiler and script")
    parser.add_argument("default_reader", type=Path, help="current compiler and previous script")
    parser.add_argument("new", type=Path, help="current compiler and script")
    parser.add_argument("--orders", type=int, default=50000)
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()
    if args.rounds < 1 or args.orders < 1:
        parser.error("rounds and orders must be positive")
    with tempfile.TemporaryDirectory() as tmp:
        report = compare(Path(tmp), args)
    print(json.dumps(report, indent=2))
    sys.exit(int(report["failed"]))

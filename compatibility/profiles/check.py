"""Check the exact two-release inventory before combining local profile results."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import run
import phpt


def combine(reports):
    expected = {(v, name): value for v in run.COUNTS for name, value in run.manifest(v).items()}
    rows = []
    profiles = set()
    for report in reports:
        version = report["environment"]["version"]
        profile = report["profile"]
        if (version, profile) in profiles or not report["results"] or report["local"] is not True:
            raise ValueError(f"duplicate, empty or nonlocal profile {version} {profile}")
        profiles.add((version, profile))
        for row in report["results"]:
            key = version, row["test"]
            if expected.pop(key, None) != (profile, row["sha256"]):
                raise ValueError(f"unexpected, changed or repeated case {key}")
            if row["status"] not in phpt.STATUSES or row["verdict"] != phpt.verdict(row):
                raise ValueError(f"inconsistent verdict {key}")
            if row["status"] == "PASS" and not (
                    "stock_exit" in row and row.get("run") == row.get("vm") == "PASS"
                    and "pack_diagnostic" not in row):
                raise ValueError(f"incomplete comparison {key}")
            if profile == "phpdbg" and row.get("verdict") in ("PASS", "EXPECTATION_MATCH"):
                if row.get("source_control") != "PASS":
                    raise ValueError(f"missing debugger source control {key}")
            rows.append(dict(row, version=version, profile=profile))
    if expected:
        raise ValueError(f"missing {len(expected)} cases including {next(iter(expected))}")
    counts = Counter(row["status"] for row in rows)
    return {"summary": {"selected": len(rows), **{s: counts[s] for s in phpt.STATUSES}},
            "verdicts": phpt.totals(rows), "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", type=Path)
    try:
        combined = combine(json.loads(p.read_bytes()) for p in parser.parse_args().reports)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(combined, indent=2))
    return int(any(r["status"] != "PASS" for r in combined["results"]))


if __name__ == "__main__":
    sys.exit(main())

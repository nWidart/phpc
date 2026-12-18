"""Require strict results for the reviewed Linux x86-64 SDK run."""
import json
from pathlib import Path
import sys

from compare import require
from public import project

MANIFEST = Path(__file__).resolve().parents[1] / "upstream/php-8.4.29.sha256"


def check(report, revision):
    require(report.get("compiler_revision") == revision, "unexpected compiler revision")
    runtime = report["runtime"]
    require(report["version"] == "8.4.29" and runtime["os"] == "Linux"
            and runtime["machine"] == "x86_64" and runtime["int_size"] == 8
            and not runtime["zts"] and not runtime["debug"], "unexpected PHP runtime")
    require(report["baseline"] == "sdk" and report["auto_extensions"]
            and report["sdk"]["version"] == "phpc-8.4.29-linux-x86_64-v2", "unexpected SDK profile")
    pins = {name: digest for digest, name in
            (line.split("  ", 1) for line in MANIFEST.read_text().splitlines())}
    rows = report["results"]
    require(len(pins) == len(rows) == 90 and {r["test"]: r["sha256"] for r in rows} == pins,
            "expected the complete reviewed selection")
    failed = [r["test"] for r in rows if any(r.get(k) != "PASS" for k in ("status", "run", "vm", "embedded"))]
    require(not failed, f"missing strict parity for {failed}")


if __name__ == "__main__":
    raw, revision, output = sys.argv[1:]
    # Validate row and total consistency before retaining any evidence.
    report = project(json.loads(Path(raw).read_bytes()))
    Path(output).write_text(json.dumps(report, indent=2) + "\n")
    print(report["summary"], report["modes"])
    check(report, revision)

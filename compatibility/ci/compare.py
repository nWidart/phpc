"""Compare two PHPT JSON reports without executing their tests."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import sys


STATUSES = ("PASS", "FAIL", "SKIP", "UNSUPPORTED")
MODES = ("run", "vm")
DIGEST = re.compile("[0-9a-f]{64}")
# The driver reports process failures at stage boundaries. A PHP program
# printing "signal 9" or deliberately returning 137 is not a killed process.
PROCESS_FAILURE = re.compile(
    r"(?:^| \| )(?:(?:run|vm|embedded) )?(stock|SKIPIF|CLEAN|EXPECTF|EXPECTREGEX|run|pack|exec|link|embedded) "
    r"(signal (\d+), stderr|timed out after )"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value)


def validate(report):
    """Check the driver's denominator and case invariants before comparing."""
    require(isinstance(report, dict), "expected a report")
    for key in ("php", "version", "phpc", "root"):
        require(isinstance(report.get(key), str) and report[key], f"invalid {key}")
    require(digest(report.get("phpc_sha256")), "invalid compiler hash")
    if "zend_test" in report or "zend_test_sha256" in report:
        require(isinstance(report.get("zend_test"), str) and report["zend_test"]
                and digest(report.get("zend_test_sha256")), "invalid zend_test identity")
    require(type(report.get("allow_large_memory", False)) is bool, "invalid large memory policy")
    for key in ("local", "files", "allow_unlimited_memory"):
        require(type(report.get(key)) is bool, f"invalid {key}")
    require(not (report["local"] and report["files"]), "conflicting modes")
    require(isinstance(report.get("modes"), dict), "invalid modes")
    embedded = "embedded" in report["modes"]
    modes = (*MODES, "embedded") if embedded else MODES
    require(type(report.get("auto_extensions", False)) is bool, "invalid extension policy")
    require(embedded or not report.get("auto_extensions"), "automatic extensions require embedded mode")
    if embedded:
        require(not (report["local"] or report["files"] or "zend_test" in report),
                "incompatible embedded configuration")
    if "runtime_includes" in report:
        require(report["runtime_includes"] is True and (report["local"] or report["files"]),
                "runtime includes need a physical tree")
    timeout = report.get("timeout")
    require(type(timeout) in (float, int) and math.isfinite(timeout) and timeout > 0,
            "invalid timeout")
    require(type(report.get("jobs")) is int and report["jobs"] > 0, "invalid jobs")
    rows = report.get("results")
    require(isinstance(rows, list) and rows, "empty or missing results")
    cases = {}
    for row in rows:
        require(isinstance(row, dict), "invalid result")
        name = row.get("test")
        require(isinstance(name, str) and name.endswith(".phpt") and name not in cases,
                f"invalid or duplicate test {name}")
        cases[name] = row
        require(digest(row.get("sha256")), f"{name}: invalid test hash")
        fixtures = row.get("fixtures", {})
        require(isinstance(fixtures, dict) and all(map(digest, fixtures.values())),
                f"{name}: invalid fixture hashes")
        if "source_sha256" in row:
            require(digest(row["source_sha256"]), f"{name}: invalid source hash")
        if "zend_test" in row:
            require(row["zend_test"] is True and "zend_test" in report,
                    f"{name}: unexpected zend_test selection")
        status = row.get("status")
        require(status in STATUSES, f"{name}: invalid status")
        if status != "PASS":
            require(isinstance(row.get("reason"), str) and row["reason"], f"{name}: missing reason")
        require(embedded or "embedded" not in row, f"{name}: unexpected embedded result")
        if any(key in row for key in (*modes, "stock_exit", "pack_diagnostic")):
            require(type(row.get("stock_exit")) is int and 0 <= row["stock_exit"] <= 255
                    and all(row.get(mode) in ("PASS", "FAIL") for mode in modes),
                    f"{name}: incomplete comparison")
            expected = "PASS" if all(row[m] == "PASS" for m in modes) else "FAIL"
            require(status == expected, f"{name}: inconsistent execution status")
            if "pack_diagnostic" in row:
                require(row["vm"] == "FAIL" and row["pack_diagnostic"] in ("MATCH", "DIFFER")
                        and (row["pack_diagnostic"] != "MATCH" or row["stock_exit"] == 255),
                        f"{name}: inconsistent diagnostic")
        else:
            require(status != "PASS", f"{name}: no execution")
    counts = Counter(row["status"] for row in rows)
    require(report.get("summary") == dict(selected=len(rows), **{s: counts[s] for s in STATUSES}),
            "inconsistent summary")
    for key, fields, states in (("modes", modes, ("PASS", "FAIL")),
                                ("pack_diagnostics", ("pack_diagnostic",), ("MATCH", "DIFFER"))):
        totals = {field: {s: sum(r.get(field) == s for r in rows) for s in states}
                  for field in fields}
        require(report.get(key) == (totals if key == "modes" else totals["pack_diagnostic"]),
                f"inconsistent {key}")
    return cases


def hazards(row):
    if row["status"] != "FAIL":
        return
    for match in PROCESS_FAILURE.finditer(row["reason"]):
        stage, _, number = match.groups()
        if number:
            yield {"kind": "signal", "stage": stage, "signal": int(number)}
        else:
            yield {"kind": "timeout", "stage": stage}
    # phpc run can outlive a signalled PHP child. php_exit then writes a
    # diagnostic and returns 128 + signal, which alone is ambiguous.
    for part in row["reason"].split(" | "):
        if part.startswith(("run ", "vm ")) and "stderr byte " in part:
            marker = re.search(r"phpc: PHP terminated by signal (\d+)", part.rsplit(", got ", 1)[-1])
            if marker:
                yield {"kind": "signal", "stage": part.split()[0], "signal": int(marker[1])}


def compare(before, after):
    old, new = validate(before), validate(after)
    changed = [key for key in ("php", "version", "local", "files", "timeout", "jobs",
                               "allow_unlimited_memory", "allow_large_memory",
                               "zend_test_sha256", "runtime_includes", "environment")
               if before.get(key) != after.get(key)]
    if before["modes"].keys() != after["modes"].keys():
        changed.append("modes")
    if before.get("auto_extensions", False) != after.get("auto_extensions", False):
        changed.append("auto_extensions")
    for name in sorted(old.keys() & new.keys()):
        for key in ("sha256", "fixtures", "source_sha256", "zend_test"):
            if old[name].get(key) != new[name].get(key):
                changed.append(f"{name}: {key}")
    if changed:
        return {"status": "incomparable", "changed": changed}

    regressions = []
    for name in sorted(old.keys() | new.keys()):
        previous, current = old.get(name, {}), new.get(name, {})
        issues = []
        if not current:
            issues.append({"kind": "dropped"})
        else:
            issues.extend(hazards(current))
            if current["status"] != previous.get("status") and current["status"] != "PASS":
                issues.append({"kind": current["status"].lower()})
            if "stock_exit" in previous and previous["stock_exit"] != current.get("stock_exit"):
                issues.append({"kind": "stock_exit"})
            for mode in before["modes"]:
                if previous.get(mode) == "PASS" and current.get(mode) != "PASS":
                    issues.append({"kind": mode})
            if (previous.get("pack_diagnostic") == "MATCH" and current.get("vm") != "PASS"
                    and current.get("pack_diagnostic") != "MATCH"):
                issues.append({"kind": "diagnostic"})
        if issues:
            regressions.append({"test": name, "issues": issues, "before": previous, "after": current})
    return {"status": "regression" if regressions else "ok", "regressions": regressions,
            "added": sorted(new.keys() - old.keys()),
            "before": before["summary"], "after": after["summary"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        result = compare(json.loads(args.baseline.read_text()), json.loads(args.candidate.read_text()))
    except (OSError, ValueError, OverflowError) as exc:
        result = {"status": "invalid", "error": str(exc)}
    print(json.dumps(result, indent=2))
    return {"ok": 0, "regression": 1}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())

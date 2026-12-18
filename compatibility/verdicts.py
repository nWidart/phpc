"""Additional PHPT accounting. Never change the strict driver status or exit code."""
from collections import Counter


VERDICTS = ("PASS", "EXPECTED_REJECTION", "EXPECTATION_MATCH", "XFAIL", "XPASS",
            "FAIL", "SKIP", "UNSUPPORTED")


def verdict(row):
    if row["status"] != "FAIL" or "stock_exit" not in row:
        return row["status"]
    failed = {m for m in ("run", "vm", "embedded") if row.get(m) == "FAIL"}
    if "xfail" in row:
        if failed:
            return "FAIL"
        return "XFAIL" if row["stock_expectation"] == "DIFFER" else "XPASS"
    if row.get("pack_diagnostic") == "MATCH" and failed == {"vm"}:
        return "EXPECTED_REJECTION"
    # Only ordinary stdout differences with unchanged status and stderr
    # can have an independent, successful PHPT match.
    if failed and all(row.get("expectations", {}).get(m) == "MATCH" for m in failed):
        return "EXPECTATION_MATCH"
    return "FAIL"


def totals(rows):
    counts = Counter(verdict(row) for row in rows)
    return {"selected": sum(counts.values()), **{key: counts[key] for key in VERDICTS}}

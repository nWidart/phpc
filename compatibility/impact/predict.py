"""Advisory comparison for a complete, fixed PHPT cohort."""
import re

SCHEMA = 1
CASES = {
    "arithmetic.phpt": "f241a1bd32befe726ae0e1bf947efc972205ca9fdbcb4ef7002da5b57bfd5eb2",
    "loops.phpt": "705be5163c10d204702661dcc841e3042d26d39f9fce67f96499c8401122553a",
    "strings.phpt": "fbda659427eee6971f8392150ed9853ac832297dd017ab009f5ab27302730bb1",
}


def reverse_index(evidence, provenance):
    if evidence.keys() != CASES.keys() or not all(evidence.values()):
        raise ValueError("incomplete coverage")
    reverse = {}
    for case, hits in evidence.items():
        for location in hits:
            reverse.setdefault(location, set()).add(case)
    return {
        "schema": SCHEMA,
        "provenance": provenance.copy(),
        "functions": [
            dict(file=file, start=start, end=end, tests=sorted(tests))
            for (file, start, end), tests in sorted(reverse.items())
        ],
    }


def changed_ranges(files, patch):
    """Use old-side ranges. Insertions and unmatched files need a full run."""
    ranges = []
    pending = set(files)
    path = None
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            path = None
        elif path is None and line.startswith("--- a/"):
            path = line[6:]
        elif line.startswith("@@ "):
            match = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if path not in files or not match:
                return None
            first, count, _, added = (int(value or 1) for value in match.groups())
            if not count or added != count:
                return None
            pending.discard(path)
            ranges.append((path, first, first + count - 1))
    return None if pending else ranges


def predict(index, expected, ranges):
    if index["schema"] != SCHEMA or index["provenance"] != expected:
        return set(CASES), "stale"
    if not ranges:
        return set(CASES), "unknown_change"
    selected = set()
    for path, first, last in ranges:
        matches = [f for f in index["functions"]
                   if f["file"] == path and f["start"] <= first and last <= f["end"]]
        if not matches:
            return set(CASES), "unseen"
        for f in matches:
            selected.update(f["tests"])
    return selected, None


def compare(before, after, selected, fallback):
    for rows in (before, after):
        if rows.keys() != CASES.keys() or not set(rows.values()) <= {"PASS", "FAIL"}:
            raise ValueError("incomplete outcomes")
    regressions = {case for case in CASES if before[case] == "PASS" and after[case] == "FAIL"}
    missed = regressions - selected
    return dict(advisory=True, base_results=before, head_results=after,
                predicted=sorted(selected), fallback=fallback,
                regressions=sorted(regressions), missed=sorted(missed),
                recall=None if fallback or not regressions else 1 - len(missed) / len(regressions))

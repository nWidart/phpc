"""Build the sanitized reachability baseline from a certified Linux census.

Reads the private `census.json` and `verified.json` of one certification
run, repeats the certification checks, and prints counts only: no rows,
transcripts, reasons, provenance or raw reports. Never invokes PHP or runs a
PHPT section. Run it only on a census that CI certified.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys

import reachability
from reachability import VERSION, OUTCOMES

sys.path.insert(0, str(reachability.COMPAT / "ci"))
import certify  # noqa: E402
import reviewed  # noqa: E402

evidence = reviewed.evidence


def group(path, outcome):
    """The reviewed evidence that accepts one certified non-passing path."""
    if outcome == "comparison_failure" and path in evidence.KNOWN_FAILURES:
        return "known-failure"
    if outcome == "expectation_only":
        if path in evidence.EXPECTATION_ONLY:
            return "staged-path-digest"
        for name, table in (("relocated-length", reviewed.PATH_LENGTH_DUMPS),
                            ("value-length", reviewed.VALUE_DUMPS),
                            ("path-length", reviewed.PATH_DUMPS),
                            ("printed-dump", reviewed.DUMPS)):
            if path in table:
                return name
    if outcome == "harness_error":
        if path in evidence.REFUSALS:
            return "compile-refusal"
        if path in reviewed.INVALID_UTF8:
            return "invalid-utf8"
        if path in reviewed.HALT_REFUSALS:
            return "halt-compiler-payload"
        if path in reviewed.REJECTIONS:
            return "compile-rejection"
    if outcome == "matching_rejection":
        return "matching-rejection"
    if outcome == "xfail" and path in evidence.XFAILS:
        return "upstream-xfail"
    if outcome == "diagnostic_only" and path in evidence.UNSEEDED:
        return "unseeded"
    if outcome in ("skip", "unsupported") and reviewed.UNEXECUTED.get(path, ("",))[0] == outcome:
        return "reviewed-unexecuted"
    raise ValueError(f"no reviewed evidence for {outcome} at {path}")


def build(data, verified, static, platform="linux"):
    """Return the sanitized baseline for one certified census."""
    revision = verified["revision"]
    # Repeat certification: owners, outcomes, exceptions and totals.
    evidence.require(certify.certificate(data, revision) == verified,
                     "census does not reproduce its certificate")
    commit, total = evidence.RELEASES[VERSION]
    evidence.require(data["commit"] == commit and len(static) == total,
                     "census and release differ")
    outcomes = {row["test"]: row["outcome"] for row in data["results"]}
    owners = {row["test"]: row["selection"] for row in data["results"]}
    rows = defaultdict(Counter)
    groups = defaultdict(Counter)
    calibration = defaultdict(Counter)
    rejections = Counter()
    for path, outcome in outcomes.items():
        rows[owners[path]][outcome] += 1
        key = reachability.calibration_key(static[path])
        calibration[key]["paths"] += 1
        calibration[key]["pass"] += outcome == "pass"
        if outcome == "pass":
            continue
        name = group(path, outcome)
        groups[outcome][name] += 1
        if name in reachability.REJECTION_GROUPS:
            rejections[static[path].signal] += 1
    # Every reviewed exception must have been measured with its reviewed outcome.
    for paths, outcome in ((evidence.KNOWN_FAILURES, "comparison_failure"),
                           (evidence.EXPECTATION_ONLY, "expectation_only"),
                           (evidence.REFUSALS, "harness_error"),
                           (evidence.XFAILS, "xfail"),
                           (evidence.UNSEEDED, "diagnostic_only")):
        evidence.require(all(outcomes.get(path) == outcome for path in paths),
                         f"reviewed {outcome} path missing from the certificate")
    selections = {}
    for name in sorted(rows):
        counts = {key: rows[name][key] for key in OUTCOMES if rows[name][key]}
        selections[name] = {"sha256": evidence.SELECTIONS[name].sha256,
                            "paths": sum(counts.values()), **counts}
    certificate = {
        "platform": platform,
        "sdk": data["sdk"],
        "revision": revision,
        "registry": reachability.registry_digest({name: evidence.SELECTIONS[name].sha256
                                                  for name in data["selections"]}),
        "paths": len(outcomes),
        "counts": data["counts"],
        "selections": selections,
        "evidence": {outcome: dict(sorted(groups[outcome].items()))
                     for outcome in OUTCOMES if groups[outcome]},
        "compile_signal": {"flagged": sum(static[path].signal for path in outcomes),
                           "flagged_rejection": rejections[True],
                           "unflagged_rejection": rejections[False]},
        "calibration": {key: {"paths": row["paths"], "pass": row["pass"]}
                        for key, row in sorted(calibration.items())},
    }
    return {"version": VERSION, "total": total, "certificate": certificate, "reported": {}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="trusted local php-src repository with the tag")
    parser.add_argument("census", type=Path, help="private census.json of a certified run")
    parser.add_argument("verified", type=Path, help="verified.json issued for the same run")
    args = parser.parse_args()
    try:
        data = evidence.decode(args.census.read_bytes())
        verified = evidence.decode(args.verified.read_bytes())
        _, _, _, static = reachability.collect(args.repo)
        baseline = build(data, verified, static)
        sys.stdout.write(json.dumps(baseline, indent=2) + "\n")
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

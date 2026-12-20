"""Cross-check a successful full census artifact before certifying a revision."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

import reviewed
from reviewed import evidence, require, VERSION


def owners():
    paths = {}
    for name, selection in evidence.SELECTIONS.items():
        raw = selection.manifest.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == selection.sha256, f"changed manifest: {name}")
        for line in raw.decode().splitlines():
            paths.setdefault(line.split("  ", 1)[1], name)
    return paths


def certificate(data, revision):
    commit, total = evidence.RELEASES[VERSION]
    require(data["compiler_revision"] == revision and re.fullmatch("[0-9a-f]{40}", revision),
            "wrong candidate")
    require(data["version"] == VERSION and data["commit"] == commit and
            data["sdk"] == "phpc-8.4.29-linux-aarch64-v2" and data["profile"] == "sdk-full" and
            data["provenance"] == "report" and data["status"] == "ok", "wrong census identity or gate")
    for key in ("phpc_sha256", "sdk_fingerprint"):
        require(re.fullmatch("[0-9a-f]{64}", data[key]), f"invalid {key}")
    require(data["selections"] == sorted(evidence.SELECTIONS), "incomplete registry")
    expected = owners()
    outcomes = {}
    known = refused = patterns = 0
    for row in data["results"]:
        path, outcome = row["test"], row["outcome"]
        require(path in expected and path not in outcomes and expected[path] == row["selection"],
                "unexpected path, duplicate or wrong owner")
        require(row["unexpected"] is False, "unexpected result")
        # Every COMPLETE_EVIDENCE path carries its transcript digests, and no other path does.
        # Only a refusal path also carries the driver's pack and link comparisons,
        # and only a truncated trace its trace digests.
        require(("transcripts" in row) == (path in evidence.COMPLETE_EVIDENCE)
                and ("traces" in row) == (path in evidence.TRACE_EXPECTATIONS)
                and ("diagnostics" in row) == (path in evidence.REFUSALS), "missing transcript evidence")
        modes = tuple(row[mode] for mode in evidence.MODES)
        if outcome == "pass":
            # Stock misses a reviewed XFAIL expectation, so it can never be a strict pass.
            require(modes == ("PASS", "PASS", "PASS") and path not in evidence.XFAILS
                    and path not in evidence.UNSEEDED,
                    "missing strict comparison or relabeled upstream XFAIL or unseeded diagnostic")
            # A fixed known failure keeps its pass only with new target transcripts.
            # A pass of a refusal path needs evidence that every target executed.
            require("transcripts" not in row
                    or (evidence.executed_transcripts(path, row["transcripts"]) if path in evidence.REFUSALS
                        else evidence.fixed_transcripts(path, row["transcripts"], row.get("traces"))),
                    "strict pass with missing or reviewed failure transcripts")
        elif outcome == "comparison_failure":
            # A known failure stays a failure in the tested denominator and earns no credit.
            require(modes == ("PASS", "FAIL", "FAIL") and evidence.known_transcripts(path, row.get("transcripts")),
                    "unrecognized known failure")
            known += 1
        elif outcome == "expectation_only" and path in evidence.EXPECTATION_ONLY:
            # A reviewed expectation-only comparison stays a failed comparison and earns no credit.
            require(modes == ("PASS", "FAIL", "FAIL")
                    and evidence.pattern_transcripts(path, row.get("transcripts"), row.get("traces")),
                    "unrecognized expectation-only comparison")
            patterns += 1
        elif outcome == "xfail":
            require(modes == ("PASS", "PASS", "PASS") and path in evidence.XFAILS,
                    "unrecognized upstream XFAIL")
        elif outcome == "diagnostic_only":
            # A chance match on an unseeded value is executed but never a strict pass.
            require(all(mode in ("PASS", "FAIL") for mode in modes) and path in evidence.UNSEEDED,
                    "unrecognized unseeded diagnostic")
        elif outcome in ("skip", "unsupported"):
            require(modes == (None,) * 3 and reviewed.UNEXECUTED.get(path, ("",))[0] == outcome,
                    "unrecognized exception")
        elif outcome == "harness_error" and path in evidence.REFUSALS:
            # A refusal never executed a target. It stays a harness_error and earns no credit.
            require(modes == ("PASS", "FAIL", "FAIL")
                    and evidence.refused_evidence(path, row["transcripts"], row["diagnostics"]),
                    "unrecognized refusal")
            refused += 1
        else:
            require(modes == ("PASS", "FAIL", "FAIL") and (
                (outcome == "expectation_only" and path in reviewed.DUMPS) or
                (outcome == "harness_error" and path in reviewed.REJECTIONS)
            ), "unrecognized exception")
        outcomes[path] = outcome
    require(outcomes.keys() == expected.keys(), "missing reviewed path")
    for key, value in evidence.summarize(range(total), outcomes).items():
        require(data[key] == value, f"inconsistent {key}")
    return dict(revision=revision, matches=data["counts"]["pass"], total=total,
                paths=len(expected), known_failures=known, expectation_only=patterns, refusals=refused,
                version=VERSION)


if __name__ == "__main__":
    result = certificate(evidence.decode(Path(sys.argv[1]).read_bytes()), os.environ["GITHUB_SHA"])
    Path("verified.json").write_text(json.dumps(result) + "\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"PHP {VERSION} · {result['matches']:,} / {result['total']:,} strict matches "
              f"({100 * result['matches'] / result['total']:.3f}%) · {result['paths']:,} reviewed paths "
              f"· {result['known_failures']} known comparison failures "
              f"· {result['expectation_only']} pinned expectation-only comparisons "
              f"· {result['refusals']} reviewed refusals "
              f"at `{result['revision']}`", file=summary)

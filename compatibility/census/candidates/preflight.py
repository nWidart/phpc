"""Check unregistered numbered batches and their reports offline, as registration would.

Reads pinned Git blobs and the given reports only. Never runs PHP or a PHPT,
and never changes a selection, pool, exception, denominator or score. The
batches join the registry only in memory, for the duration of the check.

Prints aggregate counts and blockers only. It never prints a report row, a
failure reason or a path recorded in a report.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
from pathlib import Path
import sys

import candidates
from candidates import VERSION, evidence

sys.path.insert(0, str(candidates.HERE.parents[1] / "ci"))
import distributed  # noqa: E402
import reviewed  # noqa: E402

SHARDS = candidates.HERE.parents[1] / "shards"


@contextmanager
def registered(policies):
    """Add trusted batch policies to the census registry, then restore it."""
    saved = dict(evidence.SELECTIONS)
    evidence.SELECTIONS.update(policies)
    try:
        yield
    finally:
        evidence.SELECTIONS.clear()
        evidence.SELECTIONS.update(saved)


def counts(name, values):
    return " ".join(f"{key} {values[key]}" for key in evidence.OUTCOMES) + f" {name} {sum(values.values())}"


def preflight(repo, revision, policies, reports):
    """Validate the batches and reports, then list what still blocks registration.

    Raises ValueError when a batch or report fails a census check. Returns the
    deterministic text and whether any registration gate remains.
    """
    evidence.require(policies and policies.keys() == reports.keys(), "expected one report per batch")
    pins, claimed, pool = candidates.collect(repo)
    frozen = candidates.HERE / f"php-{VERSION}.candidates"
    evidence.require(candidates.summary(pins, claimed, pool) == frozen.read_bytes(),
                     f"candidates differ from frozen {frozen.name}")
    # The #441 checks: canonical names, reviewed pins, original scope, remaining pool, disjoint.
    lines = [candidates.consume(pins, pool, policies).decode()]
    with registered(policies):
        # Every census check, including overlap with each registered manifest
        # and one compiler and SDK identity across all reports.
        summary = evidence.census(VERSION, repo, revision, reports)
        outcomes, unexpected, refused = Counter(), Counter(), Counter()
        for name in sorted(reports):
            batch, surprises = Counter(), Counter()
            for row in evidence.decode(reports[name])["results"]:
                outcome = evidence.classify(row)
                batch[outcome] += 1
                # The public Linux census reports a regression for any row it does not accept.
                if not reviewed.accepted(row, outcome, summary["sdk"]):
                    surprises[outcome] += 1
                    # The pack step matched stock. This says nothing about the embedded link.
                    refused[outcome] += row.get("pack_diagnostic") == "MATCH"
            outcomes.update(batch)
            unexpected.update(surprises)
            lines.append(f"report {name} sha256 {hashlib.sha256(reports[name]).hexdigest()} "
                         f"{counts('cases', batch)} unexpected {sum(surprises.values())}\n")
    lines.append(f"identity revision {revision} phpc {summary['phpc_sha256']} sdk {summary['sdk']} "
                 f"fingerprint {summary['sdk_fingerprint']}\n")
    lines.append(f"total {counts('cases', outcomes)} unexpected {sum(unexpected.values())}\n")
    blockers = []
    if summary["sdk"] != distributed.SDK:
        blockers.append(f"blocker target {summary['sdk']} requires {distributed.SDK}\n")
    blockers += [f"blocker unexpected {outcome} {unexpected[outcome]} pack_match {refused[outcome]}\n"
                 for outcome in evidence.OUTCOMES if unexpected[outcome]]
    lines += blockers
    lines.append(f"status {'blocked' if blockers else 'ready'}\n")
    return "".join(lines).encode(), bool(blockers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="trusted local php-src repository with the tag")
    parser.add_argument("--revision", required=True, help="full phpc commit recorded by every report")
    parser.add_argument("--batch", nargs=4, action="append", required=True,
                        metavar=("NAME", "SIZE", "SHA256", "REPORT"),
                        help="a batch named SCOPE-N with N of 2 or more, its reviewed case count "
                             "and manifest SHA-256, then the driver report")
    args = parser.parse_args()
    # Exception text can carry private paths or report-controlled fields.
    # Print only a fixed message for the stage that failed.
    stage = "invalid batch arguments"
    try:
        names = [name for name, *_ in args.batch]
        evidence.require(len(names) == len(set(names)), "duplicate batch")
        policies = {name: candidates.batch_policy(name, SHARDS / name / f"php-{VERSION}.sha256", size, sha256)
                    for name, size, sha256, _ in args.batch}
        stage = "cannot read a report"
        reports = {name: Path(report).read_bytes() for name, *_, report in args.batch}
        stage = "batches or reports failed validation"
        text, blocked = preflight(args.repo, args.revision, policies, reports)
    except Exception:  # noqa: BLE001 - malformed reports can raise any type
        parser.error(stage)
    sys.stdout.buffer.write(text)
    sys.exit(1 if blocked else 0)


if __name__ == "__main__":
    main()

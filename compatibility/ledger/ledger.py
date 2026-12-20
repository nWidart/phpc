"""Build an offline compatibility ledger from one current, reviewed census snapshot."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "census"))
import evidence
import inventory
from evidence import require


IDENTITY = ("version", "commit", "profile", "compiler_revision", "phpc_sha256",
            "sdk", "sdk_fingerprint")
VIEWS = ("strict", *evidence.MODES)
UNCLAIMED = "(unclaimed)"
CONFLICT = "(conflict)"


def project(row):
    """Retain only census outcomes, never driver messages or program output."""
    strict = evidence.classify(row)
    result = {"strict": strict}
    for mode in evidence.MODES:
        if strict in ("xfail", "diagnostic_only"):
            # Stock missed the expectation, or the transcript prints an unseeded
            # value, so a matching mode earns no credit.
            outcome = strict
        elif row.get(mode) == "PASS":
            outcome = "pass"
        elif mode == "vm" and row.get("pack_diagnostic") == "MATCH":
            outcome = "matching_rejection"
        elif strict == "comparison_failure" and row.get("expectations", {}).get(mode) == "MATCH":
            outcome = "expectation_only"
        else:
            # A combined harness error cannot prove completion of a failed mode.
            outcome = strict
        result[mode] = outcome
    return result


def import_snapshot(version, repo, trusted, reports, provenance):
    require(isinstance(trusted, dict) and all(isinstance(trusted.get(k), str) for k in IDENTITY),
            "missing trusted census identity")
    # Use immutable input bytes for both validation and projection. The census
    # verifies selection completeness, provenance and agreement on overlaps.
    census = evidence.census(version, repo, trusted["compiler_revision"], reports, provenance)
    require(all(census[k] == trusted[k] for k in IDENTITY), "unexpected census identity")
    rows = {row["test"]: project(row) for raw in reports.values()
            for row in evidence.decode(raw)["results"]}
    return census, rows


def ownership(pins, claims):
    owners = defaultdict(set)
    for owner, manifest in claims:
        require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", owner), "invalid owner")
        lines = Path(manifest).read_text(encoding="utf-8").splitlines()
        require(lines, "empty claim")
        for line in lines:
            digest, _, path = line.partition("  ")
            require(pins.get(path) == digest, "claim does not match release pin")
            owners[path].add(owner)
    return owners


def summarize(paths, rows):
    return {view: evidence.summarize(paths, {p: rows[p][view] for p in paths if p in rows})
            for view in VIEWS}


def partition(pins, owners):
    """Keep conflicted paths in the denominator without crediting either owner."""
    suites = defaultdict(list)
    groups = defaultdict(list)
    conflicts = {}
    queue = {}
    for shard, data in inventory.shards(pins):
        suite = shard.rsplit("/", 1)[0]
        paths = [line.split("  ", 1)[1] for line in data.decode().splitlines()]
        suites[suite].extend(paths)
        entry = dict(total=len(paths), unclaimed=[], assigned={}, conflicts=[])
        for path in paths:
            names = sorted(owners.get(path, ()))
            if not names:
                owner = UNCLAIMED
                entry["unclaimed"].append(path)
            elif len(names) == 1:
                owner = names[0]
                entry["assigned"][path] = owner
            else:
                owner = CONFLICT
                conflicts[path] = names
                entry["conflicts"].append(path)
            groups[owner].append(path)
        queue[shard] = entry
    return suites, groups, conflicts, queue


def build(version, repo, trusted, reports, provenance=None, claims=()):
    census, rows = import_snapshot(version, repo, trusted, reports, provenance)
    # census() returns totals only. Expand the same frozen manifest for the queue.
    pins = inventory.inventory(repo, version)
    totals = summarize(pins, rows)
    require(all(census[k] == v for k, v in totals["strict"].items()),
            "case projection differs from census")
    suites, groups, conflicts, queue = partition(pins, ownership(pins, claims))

    return dict(schema="phpc-ledger-v1", identity={k: census[k] for k in IDENTITY},
                manifest_sha256=hashlib.sha256(inventory.manifest(version, pins)).hexdigest(),
                provenance=census["provenance"], selections=census["selections"],
                totals=totals, suites={s: summarize(ps, rows) for s, ps in suites.items()},
                owners={o: summarize(ps, rows) for o, ps in groups.items()},
                conflicts=conflicts, queue=queue, evidence=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=inventory.RELEASES)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--trust", required=True, type=Path, help="trusted census identity JSON")
    parser.add_argument("--provenance", type=Path, help="bound census sidecar for null revisions")
    parser.add_argument("--report", nargs=2, action="append", required=True,
                        metavar=("SELECTION", "FILE"))
    parser.add_argument("--claim", nargs=2, action="append", default=[], metavar=("OWNER", "MANIFEST"))
    parser.add_argument("--html", action="store_true", help="render self-contained HTML instead of JSON")
    args = parser.parse_args()
    try:
        reports = {}
        for name, file in args.report:
            require(name in evidence.SELECTIONS, "unknown selection")
            raw = Path(file).read_bytes()
            require(reports.setdefault(name, raw) == raw, "conflicting snapshots for selection")
        trusted = evidence.decode(args.trust.read_bytes())
        provenance = evidence.decode(args.provenance.read_bytes()) if args.provenance else None
        result = build(args.version, args.repo, trusted, reports, provenance, args.claim)
    except (ValueError, OSError, OverflowError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    if args.html:
        from render import render
        print(render(result))
    else:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["conflicts"] else 0


if __name__ == "__main__":
    sys.exit(main())

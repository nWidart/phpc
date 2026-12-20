"""Plan, validate and combine isolated runs of the reviewed Linux census."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

import reviewed
from reviewed import evidence, require, VERSION
from compare import digest

MAX_WORKERS = 6
SDK = f"phpc-{VERSION}-linux-aarch64-v2"


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def controls(name):
    policy = evidence.SELECTIONS[name]
    return dict(manifest=policy.sha256, jobs=policy.jobs[0], timeout=policy.timeout)


def schedule(history):
    """Longest processing time first, with two single-selection lanes per runner."""
    registry = evidence.SELECTIONS
    measured = {}
    for name in registry:
        item = history.get(name)
        if (isinstance(item, dict) and item.get("controls") == controls(name)
                and type(item.get("ms")) is int and 0 < item["ms"] <= 3600000):
            measured[name] = item["ms"]
    unit = statistics.median(measured[n] / registry[n].size for n in measured) if measured else 1
    costs = {n: measured.get(n, unit * p.size) for n, p in registry.items()}
    workers = min(MAX_WORKERS, (len(registry) + 1) // 2)
    lanes = [[] for _ in range(2 * workers)]
    loads = [0] * len(lanes)
    for name in sorted(registry, key=costs.get, reverse=True):
        lane = min(range(len(lanes)), key=loads.__getitem__)
        lanes[lane].append(name)
        loads[lane] += costs[name]
    print(f"Using {len(measured)} measured costs for {len(registry)} selections")
    return [lanes[i::workers] for i in range(workers)]


def plan(directory):
    history = {}
    try:
        data = evidence.decode((directory / "history.json").read_bytes())
        if isinstance(data, dict):
            history = data
    except (OSError, ValueError):
        pass
    groups = schedule(history)
    # Probe the exact tagged image before distribution. The SDK digest uses
    # the same canonical serialization as evidence.census.
    probe = """
import json, os
from compatibility import fingerprint, phpt
os.environ["PATH"] = os.environ["PHPC_EMBED_RUNTIME"] + "/bin:" + os.environ["PATH"]
sdk = fingerprint.embedded(phpt.checked, phpt.HERE, 30, os.environ["PHPC_EMBED_RUNTIME"], False)
print(json.dumps([fingerprint.sha256("target/release/phpc"), sdk]))
"""
    compiler, sdk = evidence.decode(subprocess.check_output([
        "docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534",
        "--tmpfs", "/tmp:size=64m,mode=1777", "phpc-census", "python3", "-B", "-c", probe]))
    require(digest(compiler) and sdk["version"] == SDK, "unexpected candidate")
    image = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}",
                                     "phpc-census"], text=True).strip()
    require(image.startswith("sha256:") and digest(image[7:]), "invalid image id")
    candidate = dict(revision=os.environ["GITHUB_SHA"], image=image, phpc_sha256=compiler,
                     sdk_fingerprint=fingerprint(sdk), groups=groups)
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("candidate=" + json.dumps(candidate), file=out)
        print("workers=" + json.dumps(list(range(len(groups)))), file=out)


def sanitize(name, raw, expected, candidate):
    report = evidence.decode(raw)
    cases = evidence.validate_report(report, name, VERSION, expected)
    require(report["jobs"] == controls(name)["jobs"], "changed job count")
    require(report["compiler_revision"] == candidate["revision"]
            and report["phpc_sha256"] == candidate["phpc_sha256"]
            and report["sdk"]["version"] == SDK
            and fingerprint(report["sdk"]) == candidate["sdk_fingerprint"],
            "candidate mismatch")
    rows = {}
    for path, row in cases.items():
        outcome = evidence.classify(row)
        rows[path] = dict(outcome=outcome, unexpected=not reviewed.accepted(row, outcome, SDK),
                          row_sha256=fingerprint(row), **{m: row.get(m) for m in evidence.MODES},
                          **reviewed.known_evidence(row))
    return rows


def worker(repo, candidate, index):
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp).resolve()
        manifests = reviewed.stage_cases(repo, directory)
        directory.chmod(0o755)

        def run_lane(lane):
            selections = {}
            for name in lane:
                start = time.monotonic()
                raw = reviewed.run_selection(name, manifests[name], directory, candidate["revision"])
                elapsed = max(1, round(1000 * (time.monotonic() - start)))
                rows = sanitize(name, raw, manifests[name], candidate)
                selections[name] = dict(controls=controls(name), ms=elapsed, rows=rows)
            return selections

        with ThreadPoolExecutor(max_workers=2) as pool:
            batches = pool.map(run_lane, candidate["groups"][index])
            return dict(candidate=fingerprint(candidate), selections=evidence.unique(
                [(name, data) for batch in batches for name, data in batch.items()]
            ))


def validate_row(path, row):
    """Check one sanitized row. Only a COMPLETE_EVIDENCE path may carry driver evidence."""
    fields = {"outcome", "unexpected", "row_sha256", *evidence.MODES}
    extra = {"transcripts", "diagnostics"} if path in evidence.REFUSALS else {"transcripts"}
    if path in evidence.TRACE_EXPECTATIONS:
        extra.add("traces")
    require((row.keys() == fields or path in evidence.COMPLETE_EVIDENCE and row.keys() == fields | extra)
            and digest(row["row_sha256"]) and type(row["unexpected"]) is bool
            and row["outcome"] in evidence.OUTCOMES, "invalid sanitized evidence")
    transcripts = row.get("transcripts")
    require("transcripts" not in row or isinstance(transcripts, dict) and list(transcripts) == list(evidence.STAGES)
            and all(value is None or digest(value) for value in transcripts.values()),
            "invalid transcript evidence")
    traces = row.get("traces")
    require("traces" not in row or isinstance(traces, dict) and list(traces) == list(evidence.STAGES)
            and all(value is None or digest(value) for value in traces.values()),
            "invalid trace evidence")
    diagnostics = row.get("diagnostics")
    require("diagnostics" not in row or isinstance(diagnostics, dict) and list(diagnostics) == ["pack", "link"]
            and all(value in (None, "MATCH", "DIFFER") for value in diagnostics.values()),
            "invalid diagnostic evidence")
    modes = tuple(row[m] for m in evidence.MODES)
    passed = modes == ("PASS", "PASS", "PASS")
    executed = all(m in ("PASS", "FAIL") for m in modes)
    diagnostic = row["outcome"] == "diagnostic_only"
    require((modes == (None,) * 3 or executed)
            and (diagnostic or passed == (row["outcome"] in ("pass", "xfail")))
            # A reviewed XFAIL path is never a strict pass, and only it may be an XFAIL.
            and (row["outcome"] == "xfail") == (passed and path in evidence.XFAILS)
            # A reviewed unseeded path is never a strict pass, and only it may be diagnostic.
            and not (row["outcome"] == "pass" and path in evidence.UNSEEDED)
            and (not diagnostic or (executed and path in evidence.UNSEEDED)),
            "invalid mode evidence")
    if passed or diagnostic:
        require(not row["unexpected"], "unexpected strict pass")
        # A fixed known failure must show new target transcripts, never the reviewed failure.
        require(not passed or "transcripts" not in row
                or (evidence.executed_transcripts(path, transcripts) if path in evidence.REFUSALS
                    else evidence.fixed_transcripts(path, transcripts, traces)),
                "strict pass with missing or reviewed failure transcripts")
    elif not row["unexpected"]:
        reviewed_dump = path in reviewed.DUMPS and row["outcome"] == "expectation_only"
        rejection = path in reviewed.REJECTIONS and row["outcome"] == "harness_error"
        # A refusal stays a harness_error and needs its exact digests and both raw comparisons.
        refused = row["outcome"] == "harness_error" and evidence.refused_evidence(path, transcripts, diagnostics)
        unexecuted = reviewed.UNEXECUTED.get(path, ("",))[0] == row["outcome"]
        # A known failure stays a comparison failure and needs its exact reviewed transcripts.
        known = row["outcome"] == "comparison_failure" and evidence.known_transcripts(path, transcripts)
        # So does a reviewed expectation-only comparison, which stays expectation_only.
        pattern = row["outcome"] == "expectation_only" and evidence.pattern_transcripts(path, transcripts, traces)
        require((modes == ("PASS", "FAIL", "FAIL") and (reviewed_dump or rejection or known or pattern or refused))
                or (modes == (None,) * 3 and unexecuted), "invalid accepted outcome")


def merge(repo, candidate, batches):
    groups = candidate["groups"]
    require(batches.keys() == set(range(len(groups))), "missing or unknown worker")
    selections = {}
    for index, batch in batches.items():
        require(batch.keys() == {"candidate", "selections"}
                and batch["candidate"] == fingerprint(candidate), "wrong candidate")
        names = [name for lane in groups[index] for name in lane]
        require(len(names) == len(set(names)) and batch["selections"].keys() == set(names),
                "wrong worker selections")
        for name, data in batch["selections"].items():
            require(name not in selections, "duplicate selection")
            selections[name] = data
    require(selections.keys() == evidence.SELECTIONS.keys(), "missing or unknown selection")
    pins = evidence.inventory(repo, VERSION)
    manifests = evidence.reviewed_manifests(VERSION, pins, evidence.SELECTIONS)
    history, seen, results = {}, {}, []
    for name in evidence.SELECTIONS:
        item = selections[name]
        require(item.keys() == {"ms", "controls", "rows"} and type(item["ms"]) is int
                and 0 < item["ms"] <= 3600000
                and fingerprint(item["controls"]) == fingerprint(controls(name)), "changed controls")
        history[name] = dict(ms=item["ms"], controls=controls(name))
        require(item["rows"].keys() == manifests[name].keys(), "incomplete selection")
        for path, row in item["rows"].items():
            # Complete evidence: every COMPLETE_EVIDENCE path carries its digests, no other path does.
            # Only a truncated trace carries trace digests.
            require(("transcripts" in row) == (path in evidence.COMPLETE_EVIDENCE)
                    and ("traces" in row) == (path in evidence.TRACE_EXPECTATIONS)
                    and ("diagnostics" in row) == (path in evidence.REFUSALS), "missing transcript evidence")
            validate_row(path, row)
            if path in seen:
                require(seen[path] == row, "conflicting evidence")
                continue
            seen[path] = row
            results.append(dict(test=path, selection=name, outcome=row["outcome"],
                                unexpected=row["unexpected"], **{m: row[m] for m in evidence.MODES},
                                **{key: row[key] for key in ("transcripts", "traces", "diagnostics") if key in row}))
    summary = evidence.summarize(pins, {path: row["outcome"] for path, row in seen.items()})
    return dict(version=VERSION, commit=evidence.RELEASES[VERSION][0], profile="sdk-full",
                compiler_revision=candidate["revision"], phpc_sha256=candidate["phpc_sha256"],
                provenance="report", sdk=SDK, sdk_fingerprint=candidate["sdk_fingerprint"],
                selections=sorted(selections), **summary, results=results,
                status="regression" if any(r["unexpected"] for r in results) else "ok"), history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["plan", "worker", "merge"])
    args = parser.parse_args()
    directory = Path(os.environ["RUNNER_TEMP"])
    if args.command == "plan":
        plan(directory)
        return 0
    candidate = evidence.decode(os.environ["CANDIDATE"])
    require(candidate["revision"] == os.environ["GITHUB_SHA"], "wrong revision")
    repo = (directory / "php-src").resolve(strict=True)
    if args.command == "worker":
        batch = worker(repo, candidate, int(os.environ["WORKER"]))
        (directory / "batch.json").write_text(json.dumps(batch))
        return 0
    output = directory / "census.json"
    output.unlink(missing_ok=True)
    root = directory / "batches"
    batches = evidence.unique([(int(path.name.rsplit("-", 1)[1]),
                                evidence.decode((path / "batch.json").read_bytes()))
                               for path in root.iterdir()])
    result, history = merge(repo, candidate, batches)
    output.write_text(json.dumps(result, indent=2) + "\n")
    (directory / "history.json").write_text(json.dumps(history))
    print(result["counts"], result["verified_coverage"], result["tested_agreement"])
    for row in result["results"]:
        if row["unexpected"]:
            print("Unexpected:", row["test"], row["outcome"])
    return int(result["status"] != "ok")


if __name__ == "__main__":
    raise SystemExit(main())

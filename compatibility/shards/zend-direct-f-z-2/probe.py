"""Collect sanitized Linux transcript evidence for the 20 script-read failures.

The targeted workflow calls `scope` and, when the tested merge changes an
input of this probe, `run`. `run` stages exactly the 20 pinned PHPTs from the
verified PHP release, runs the driver with --transcript-digests in the same
isolated container as the targeted sample and writes a public summary.

The summary holds only validated counts, identities, statuses, exit codes
and digests. It never copies the driver's reason, excerpts, paths or other
free text. It never accepts, registers or credits a case: a FAIL stays a
FAIL, and equality with a macOS pin is reported as a fact, not a verdict.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from transcripts import MANIFEST, MODES, PINS, STAGES, manifest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ci"))
import targeted  # noqa: E402
from compare import digest, require, validate  # noqa: E402
from targeted import evidence, reviewed  # noqa: E402

SHARD = MANIFEST.parent.relative_to(targeted.ROOT).as_posix() + "/"
# Inputs that can change these 20 transcripts or the evidence about them.
# Shared compiler inputs fan out to every PR, so they stay with the census.
INPUTS = {
    "compatibility/phpt.py", "compatibility/match.php", "compatibility/ci/compare.py",
    "compatibility/ci/targeted.py", "src/vfs.c", "experiments/embedded/linux.Dockerfile",
    ".github/workflows/targeted.yml",
}
SDK = "phpc-8.4.29-linux-aarch64-v2"
JOBS, TIMEOUT = 2, 45
STATUSES = ("PASS", "FAIL", "SKIP", "UNSUPPORTED")
EXIT = re.compile(r"(run|vm|embedded) exit (\d+) \(stock (\d+)\)(?:,|$)")
DIFF = re.compile(r"(run|vm|embedded) std(?:out|err) byte \d+,")
REVISION = re.compile(r"[0-9a-f]{40}")


def relevant(paths):
    """Return the changed paths that should trigger the probe."""
    return sorted(p for p in paths if p in INPUTS or p.startswith(SHARD) and not p.endswith(".md"))


def stage(php_src, directory, pins=PINS):
    """Copy the pinned PHPTs after checking the release inventory and the shard manifest."""
    php_src = php_src.resolve(strict=True)
    release = evidence.inventory(php_src, reviewed.VERSION)
    sources = manifest()
    for name in pins:
        require(release.get(name) == sources.get(name), f"release pin differs: {name}")
        source = php_src / name
        require(source.resolve(strict=True) == source and source.is_file(), f"unsafe path: {name}")
        data = source.read_bytes()
        require(hashlib.sha256(data).hexdigest() == sources[name], f"changed PHPT: {name}")
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o644)
    for path in [directory, *directory.rglob("*")]:
        if path.is_dir():
            path.chmod(0o755)
    return {name: sources[name] for name in pins}


def exits(row):
    """Exit codes of executed stages, from structured fields and exact driver forms only.

    A stage without a digest did not run to completion, so its exit is unknown.
    A passing mode exited like stock. A failed mode reports a different exit
    first; a failure that starts with a stream difference kept stock's exit.
    Any other form leaves the exit unknown instead of guessing.
    """
    stock = row["stock_exit"]
    observed = row["transcripts"]
    result = {"stock": stock}
    parts = {part.split(" ", 1)[0]: part for part in row.get("reason", "").split(" | ")}
    for mode in MODES:
        code = None
        if mode in observed:
            if row[mode] == "PASS":
                code = stock
            elif (match := EXIT.match(parts.get(mode, ""))) and match[1] == mode:
                require(int(match[3]) == stock, f"{row['test']}: inconsistent stock exit")
                code = int(match[2])
            elif (match := DIFF.match(parts.get(mode, ""))) and match[1] == mode:
                code = stock
        result[mode] = code
    return result


def identity(report, revision):
    """Validate and copy only the compiler, SDK and runtime identity."""
    sdk, runtime = report["sdk"], report["runtime"]
    require(report["baseline"] == "sdk" and report["version"] == reviewed.VERSION
            and report["compiler_revision"] == revision and report.get("transcript_digests") is True
            and report["jobs"] == JOBS and report["timeout"] == TIMEOUT
            and not any(report[k] for k in ("local", "files", "auto_extensions", "allow_unlimited_memory"))
            and set(report["modes"]) == set(MODES), "unexpected driver profile or revision")
    require(sdk["version"] == SDK and runtime["os"] == "Linux" and runtime["machine"] in ("arm64", "aarch64"),
            "wrong SDK or platform")
    return dict(
        compiler_revision=revision, phpc_sha256=report["phpc_sha256"],
        sdk={k: sdk[k] for k in ("version", "libphpc_sha256", "registry_sha256", "producer_sha256")},
        runtime=dict(version=runtime["version"], os=runtime["os"], machine=runtime["machine"],
                     php_sha256=runtime["php_sha256"]),
    )


def complete(case):
    """A case is complete only when every stage left a digest and a known exit, and every mode a result."""
    return (all(case["transcripts"][s] is not None and case["exits"][s] is not None for s in STAGES)
            and all(case["modes"][m] in ("PASS", "FAIL") for m in MODES))


def pin_matches(transcripts, pinned):
    """Equality with the macOS pin per stage, or None when the stage left no digest."""
    return {s: None if transcripts[s] is None else transcripts[s] == pin for s, pin in zip(STAGES, pinned)}


def sanitize(report, revision, cases, pins=PINS):
    """Build the public summary. Never copy free text from the private report."""
    rows = validate(report)
    require(rows.keys() == cases.keys(), "report does not cover exactly the pinned paths")
    public = []
    for name in sorted(cases):
        row = rows[name]
        require(row["sha256"] == cases[name], f"{name}: test hash differs from the manifest")
        require(row["status"] in STATUSES, f"{name}: invalid status")
        executed = "stock_exit" in row and "transcripts" in row
        observed = row.get("transcripts", {})
        case = dict(test=name, sha256=row["sha256"], status=row["status"], verdict=row.get("verdict"),
                    modes={m: row.get(m) for m in MODES},
                    pack_diagnostic=row.get("pack_diagnostic"),
                    transcripts={s: observed.get(s) for s in STAGES},
                    exits=exits(row) if executed else {s: None for s in STAGES},
                    )
        case["macos_pin"] = pin_matches(case["transcripts"], pins[name])
        case["complete"] = executed and complete(case)
        public.append(case)
    return public


def summarize(data, cases):
    count = len(cases)
    data["cases"] = cases
    data["counts"] = dict(
        cases=count, complete=sum(c["complete"] for c in cases),
        status={s: sum(c["status"] == s for c in cases) for s in STATUSES},
        modes={m: {s: sum(c["modes"][m] == s for c in cases) for s in ("PASS", "FAIL")} for m in MODES},
        macos_pin={s: sum(c["macos_pin"][s] is True for c in cases) for s in STAGES},
        strict_pass=sum(c["status"] == "PASS" for c in cases), credited=0,
    )
    data["status"] = "complete" if count == len(PINS) and data["counts"]["complete"] == count else "incomplete"


def check_public(data, pins=PINS):
    """Strict schema check for the published summary: fixed keys and typed values only."""
    def exact(value, keys, where):
        require(isinstance(value, dict) and list(value) == list(keys), f"invalid {where} fields")

    def status(value):
        return value is None or value in ("PASS", "FAIL")

    top = ["schema", "kind", "revision", "status", "scope", "manifest_sha256", "php_release",
           "identity", "credit", "cases", "counts", "seconds"]
    if data.get("status") == "error":
        top.insert(4, "reason")
    exact(data, top, "summary")
    require(data["schema"] == 1 and data["kind"] == "source-read-probe" and data["credit"] == "none"
            and data["status"] in ("complete", "incomplete", "error")
            and isinstance(data["revision"], str) and REVISION.fullmatch(data["revision"])
            and digest(data["manifest_sha256"])
            and data["php_release"] == dict(tag="php-" + reviewed.VERSION,
                                            commit=evidence.RELEASES[reviewed.VERSION][0])
            and type(data["seconds"]) in (int, float) and data["seconds"] >= 0, "invalid summary")
    if data["status"] == "error":
        require(data["reason"] in REASONS, "invalid error reason")
    require(isinstance(data["scope"], list) and all(p in INPUTS or p.startswith(SHARD) for p in data["scope"]),
            "invalid scope")
    if data["identity"] is not None:
        ident = data["identity"]
        exact(ident, ["compiler_revision", "phpc_sha256", "sdk", "runtime"], "identity")
        exact(ident["sdk"], ["version", "libphpc_sha256", "registry_sha256", "producer_sha256"], "SDK")
        exact(ident["runtime"], ["version", "os", "machine", "php_sha256"], "runtime")
        require(ident["compiler_revision"] == data["revision"] and digest(ident["phpc_sha256"])
                and ident["sdk"]["version"] == SDK
                and all(digest(ident["sdk"][k]) for k in ("libphpc_sha256", "registry_sha256", "producer_sha256"))
                and ident["runtime"]["version"] == reviewed.VERSION and ident["runtime"]["os"] == "Linux"
                and ident["runtime"]["machine"] in ("arm64", "aarch64") and digest(ident["runtime"]["php_sha256"]),
                "invalid identity")
    expected = [] if data["status"] == "error" else sorted(pins)
    names = [c.get("test") if isinstance(c, dict) else None for c in data["cases"]] \
        if isinstance(data["cases"], list) else None
    require(names == expected, "cases differ from the pinned paths")
    sources = manifest()
    for case in data["cases"]:
        exact(case, ["test", "sha256", "status", "verdict", "modes", "pack_diagnostic", "transcripts",
                     "exits", "macos_pin", "complete"], "case")
        for key, keys in (("modes", MODES), ("transcripts", STAGES), ("exits", STAGES), ("macos_pin", STAGES)):
            exact(case[key], keys, f"case {key}")
        require(case["sha256"] == sources[case["test"]] and case["status"] in STATUSES
                and (case["verdict"] is None or isinstance(case["verdict"], str)
                     and re.fullmatch("[A-Z_]{2,32}", case["verdict"]))
                and all(map(status, case["modes"].values()))
                and case["pack_diagnostic"] in (None, "MATCH", "DIFFER")
                and all(v is None or digest(v) for v in case["transcripts"].values())
                and all(v is None or type(v) is int and 0 <= v <= 255 for v in case["exits"].values())
                and all(v is None or type(v) is bool for v in case["macos_pin"].values())
                and all((case["transcripts"][s] is None) == (case["macos_pin"][s] is None) for s in STAGES)
                and type(case["complete"]) is bool, f"{case['test']}: invalid case")
        # Recompute derived fields from the stage evidence. Never trust them as given.
        require(case["complete"] == complete(case), f"{case['test']}: inconsistent completeness")
        require(case["macos_pin"] == pin_matches(case["transcripts"], pins[case["test"]]),
                f"{case['test']}: inconsistent macOS pin comparison")
        modes = set(case["modes"].values())
        require(case["status"] != "PASS" or modes == {"PASS"}, f"{case['test']}: inconsistent pass")
        require("FAIL" not in modes or case["status"] == "FAIL", f"{case['test']}: inconsistent failure")
    counts = data["counts"]
    if data["cases"]:
        rebuilt = dict(data, counts=None)
        summarize(rebuilt, data["cases"])
        require(counts == rebuilt["counts"] and data["status"] == rebuilt["status"], "inconsistent counts")
        require(counts["credited"] == 0, "the probe confers no credit")
    else:
        require(data["status"] == "error" and counts == dict(cases=0), "missing cases")
    return data


REASONS = {
    "setup": "setup or release verification failed",
    "driver": "driver failed",
    "evidence": "driver evidence failed validation",
}


def execute(data, php_src, directory, image):
    data["reason"] = "setup"
    cases = stage(php_src, directory)
    data["reason"] = "driver"
    # Driver stderr can carry raw transcripts and paths. Keep it out of the job log.
    report = targeted.run("probe", sorted(cases), directory, data["revision"], image,
                          extra=("--transcript-digests",), stderr=subprocess.DEVNULL)
    data["reason"] = "evidence"
    data["identity"] = identity(report, data["revision"])
    summarize(data, sanitize(report, data["revision"], cases))
    del data["reason"]
    check_public(dict(data, seconds=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scope = commands.add_parser("scope", help="print run=true when the tested merge changes a probe input")
    scope.add_argument("revision")
    run = commands.add_parser("run", help="run the probe and write the public summary")
    run.add_argument("php_src", type=Path)
    run.add_argument("revision")
    run.add_argument("output", type=Path)
    run.add_argument("--image", default="phpc-census")
    args = parser.parse_args()
    if args.command == "scope":
        _, _, paths = targeted.changes(args.revision)
        print(f"run={'true' if relevant(paths) else 'false'}")
        return 0
    start = time.monotonic()
    _, _, paths = targeted.changes(args.revision)
    data = dict(schema=1, kind="source-read-probe", revision=args.revision, status="error", reason="setup",
                scope=relevant(paths), manifest_sha256=hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
                php_release=dict(tag="php-" + reviewed.VERSION, commit=evidence.RELEASES[reviewed.VERSION][0]),
                identity=None, credit="none", cases=[], counts=dict(cases=0))
    try:
        with tempfile.TemporaryDirectory() as tmp:
            execute(data, args.php_src, Path(tmp).resolve(), args.image)
    except Exception:  # noqa: BLE001 - any failure becomes a fixed, sanitized reason
        # Messages can quote paths or output. Log and publish the fixed reason only.
        data.setdefault("reason", "evidence")
        print(f"source-read probe error: {REASONS[data['reason']]}", file=sys.stderr)
        data.update(status="error", identity=None, cases=[], counts=dict(cases=0))
    if data["status"] == "error":
        data = {k: data[k] for k in ("schema", "kind", "revision", "status", "reason", "scope",
                                     "manifest_sha256", "php_release", "identity", "credit", "cases", "counts")}
    data["seconds"] = round(time.monotonic() - start, 3)
    check_public(data)
    args.output.write_text(json.dumps(data, indent=2) + "\n")
    print(data["status"], data["counts"])
    return int(data["status"] != "complete")


if __name__ == "__main__":
    sys.exit(main())

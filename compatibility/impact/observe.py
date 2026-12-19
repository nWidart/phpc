#!/usr/bin/env python3
"""Build a fresh, private baseline and observe the last main change."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from coverage_map import collect, digest, output
from predict import CASES, SCHEMA, changed_ranges, compare, predict, reverse_index

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def git(*args):
    return output("git", "-C", REPO, *args)


def snapshot(revision, root):
    root.mkdir()
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "-C", REPO, "archive", revision], stdout=archive,
                       stderr=subprocess.PIPE, check=True)
        archive.seek(0)
        subprocess.run(["tar", "-xf", "-", "-C", root], stdin=archive,
                       capture_output=True, check=True)
    for name, checksum in CASES.items():
        fixture = root / "compatibility/fixtures" / name
        if fixture.resolve() != fixture or digest(fixture.read_bytes()) != checksum:
            raise ValueError("unreviewed fixture")


def build(root, instrument=False):
    flags = ["--", "-C", "instrument-coverage"] if instrument else []
    output("cargo", "rustc", "--locked", "--jobs", "2", "--bin", "phpc", *flags, cwd=root)
    return root / "target/debug/phpc"


def run(root, binary, names, **env):
    result = subprocess.run(
        [sys.executable, "-B", HERE.parent / "phpt.py", "--json", "--php-src",
         root / "compatibility/fixtures", "--phpc", binary, *names],
        cwd=root, env={**os.environ, **env}, capture_output=True, timeout=180)
    report = json.loads(result.stdout)
    rows = report["results"]
    statuses = {row["test"]: row["status"] for row in rows}
    if (len(rows) != len(names) or set(statuses) != set(names)
            or result.returncode != int("FAIL" in statuses.values())
            or any(row.get("sha256") != CASES[row["test"]]
                   or row.get("run") not in {"PASS", "FAIL"} or row.get("vm") not in {"PASS", "FAIL"}
                   or (row["status"] == "PASS") != (row["run"] == row["vm"] == "PASS")
                   for row in rows)):
        raise ValueError("invalid cohort")
    return statuses, digest(json.dumps(report["runtime"], sort_keys=True).encode())


def measure(root, plain, instrumented, work, case, runtime):
    directory = work / case
    directory.mkdir()
    # Rust and Clang may use incompatible raw formats. Keep their passes separate.
    for binary, env in [
        (instrumented, dict(LLVM_PROFILE_FILE=str(directory / "%p.profraw"))),
        (plain, dict(IMPACT_ROOT=str(directory), PATH=str(work) + os.pathsep + os.environ["PATH"])),
    ]:
        statuses, actual = run(root, binary, [case], **env)
        if statuses != {case: "PASS"} or actual != runtime:
            raise ValueError("instrumentation disagreement")
    hits, gaps = collect(root, directory, instrumented)
    if not controls(root, hits):
        raise ValueError("coverage control failed")
    return hits, gaps


def controls(root, hits):
    def covered(path, fragment):
        lines = (root / path).read_text().splitlines()
        line, = [i for i, text in enumerate(lines, 1) if fragment in text]
        if lines[line] == "{":  # Clang begins at the opening brace.
            line += 1
        return any(file == path and start <= line <= end for file, start, end in hits)

    return (covered("src/backend.rs", "pub fn compile_extension(")
            and covered("src/vm.c", "static bool vm_prepare(")
            and not covered("src/embedded.rs", "pub fn build_web(")
            and not any(path == "src/embedded.c" for path, _, _ in hits))


def changes(base, head):
    args = ("diff", "--src-prefix=a/", "--dst-prefix=b/", "--no-renames", "--no-ext-diff", "--no-textconv")
    files = git(*args, "--name-only", "-z", base, head).decode().split("\0")[:-1]
    if any(not re.fullmatch(r"src/[a-zA-Z0-9_./-]+\.(rs|c)", path) for path in files):
        return None
    return changed_ranges(files, git(*args, "-U0", base, head).decode())


def observe(work, base, head):
    old, new = work / "old", work / "new"
    snapshot(base, old)
    snapshot(head, new)
    # Both full runs are unconditional. Coverage never supplies their verdicts.
    plain = work / "plain"
    shutil.copy2(build(old), plain)
    before, runtime = run(old, plain, CASES)
    candidate = build(new)
    after, current = run(new, candidate, CASES)
    if current != runtime:
        raise ValueError("runtime changed")
    provenance = dict(base=base, runtime=runtime, fixtures=CASES,
                      compiler=digest(plain.read_bytes()), modes=["run", "vm"],
                      runner=digest((HERE.parent / "phpt.py").read_bytes()),
                      rustc=digest(output("rustc", "-vV")))
    report = dict(schema=SCHEMA, base=base, head=head, candidate=digest(candidate.read_bytes()), gaps={})
    selected, fallback = set(CASES), "instrumentation"
    stage = "toolchain"
    try:
        provenance["clang"] = digest(output("clang", "--version"))
        instrumented = build(old, instrument=True)
        provenance["instrumented"] = digest(instrumented.read_bytes())
        shutil.copy2(HERE / "cc", work / "cc")
        evidence = {}
        for case in CASES:
            stage = case
            evidence[case], report["gaps"][case] = measure(
                old, plain, instrumented, work, case, runtime)
        stage = "index"
        index = reverse_index(evidence, provenance)
        report["index"] = index
        selected, fallback = predict(index, provenance, changes(base, head))
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
        report["coverage_incomplete"] = True
        report["failed_stage"] = stage
        report["provenance"] = provenance
    report.update(compare(before, after, selected, fallback))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="full trusted ancestor SHA, default HEAD^")
    args = parser.parse_args()
    if args.base and not re.fullmatch("[0-9a-f]{40}", args.base):
        parser.error("base must be a full commit SHA")
    os.umask(0o077)
    for key in ("LLVM_PROFILE_FILE", "CARGO_TARGET_DIR", "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS"):
        os.environ.pop(key, None)
    head = git("rev-parse", "HEAD").decode().strip()
    base = args.base or git("rev-parse", "HEAD^").decode().strip()
    if base not in git("rev-list", "--first-parent", head).decode().splitlines():
        parser.error("base must be on the first-parent history")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        os.environ["TMPDIR"] = str(work)
        report = observe(work, base, head)
    print(json.dumps(report, sort_keys=True))
    return int(report.get("coverage_incomplete", False))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # Never pass through tool diagnostics, raw profiles or test output.
        sys.exit("Impact observation failed. No usable comparison.")

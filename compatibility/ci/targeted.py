"""Run a partial, change-aware PHP check against the tested PR merge."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

import reviewed
from reviewed import evidence, require

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = {p.manifest.relative_to(ROOT).as_posix(): name for name, p in evidence.SELECTIONS.items()}
SMOKE = ("Zend/tests/add_002.phpt", "Zend/tests/arg_unpack/string_keys.phpt",
         "Zend/tests/array_unpack/ref1.phpt", "Zend/tests/arrow_functions/004.phpt")
# Only narrow paths with a known owner. Shared compiler and SDK inputs fan out.
FOCUS = {
    "standard-array array-functions array-transforms array-extra array-extra-2 zend-dimensions": (
        "src/parser/tables.rs", "tests/table_loops.rs", "tests/array_results.rs",
        "tests/keyed_arrays.rs", "tests/associative.rs"),
    "standard-math bcmath-values standard-array": ("src/parser/reduction.rs",
                                                   "tests/ranges.rs", "tests/bounded_reduction.rs"),
    "standard-strings string-functions string-formats strings-extra unicode-text mbstring-values": (
        "tests/byte_strings.rs",),
    "zend-objects language-classes reflection-symbols reflection-members reflection-api class-semantics": (
        "src/parser/constants.rs", "tests/properties.rs", "tests/runtime_constants.rs",
        "tests/class_dispatch.rs", "tests/methods.rs"),
    "zend-names": ("src/parser/constants.rs", "tests/runtime_constants.rs"),
    "property-hooks lazy-objects": ("tests/properties.rs",),
    "trait-composition zend-invocation": ("tests/class_dispatch.rs", "tests/methods.rs"),
    "zend-calls zend-types zend-invocation zend-type-declarations zend-type-declarations-2": (
        "tests/deep_calls.rs", "tests/linked_calls.rs", "tests/closures.rs"),
    "upstream stdlib json-filter": ("src/json.c", "src/parser/json.rs", "tests/json.rs"),
}
VM = {"tests/vm.rs"}  # The actual VM loaders are shared with embedded applications.
# Reviewed exceptions need the full SDK profile that produced them. Known failures,
# pinned expectation-only comparisons, refusals, upstream XFAILs and unseeded values
# are judged on all three modes.
EXCEPTIONS = (reviewed.REJECTIONS | reviewed.DUMPS.keys() | reviewed.UNEXECUTED.keys()
              | evidence.COMPLETE_EVIDENCE | evidence.XFAILS.keys() | evidence.UNSEEDED.keys())
NEW_SHARD = re.compile(r"compatibility/shards/([a-z0-9]+(?:-[a-z0-9]+)*)/php-8\.4\.29\.sha256")


def changes(revision, repo=ROOT):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args])

    parents = git("rev-list", "--parents", "-1", "HEAD").decode().split()
    require(len(parents) == 3 and parents[0] == revision, "expected the tested two-parent merge")
    _, base, head = parents
    # Compare trees, not PR head vs base. Splitting renames gives both paths
    # even for moves across selection boundaries or major rewrites.
    raw = git("diff", "--no-renames", "--name-only", "-z", base, revision, "--")
    return base, head, [p.decode(errors="surrogateescape") for p in raw.split(b"\0") if p]


def awaiting_registration(paths, base, revision, repo, manifests, root=ROOT):
    """Allow only additions. Never stage unregistered cases for execution."""
    candidates = [p for p in paths if NEW_SHARD.fullmatch(p)]
    if not candidates:
        return {}
    added = subprocess.check_output(["git", "-C", root, "diff", "--no-renames", "--diff-filter=A",
                                     "--name-only", "-z", base, revision, "--", *candidates])
    additions = set(added.split(b"\0"))
    pending = sorted(p for p in candidates if p.encode() in additions)
    if not pending:
        return {}
    inventory = evidence.inventory(repo, reviewed.VERSION)
    claimed = {p for group in manifests.values() for p in group}
    # Earlier pin-only PRs also own their cases before registration.
    for file in (root / "compatibility/shards").glob("*/php-8.4.29.sha256"):
        require(file.resolve(strict=True) == file and file.is_file(), "unsafe shard path")
        if file.relative_to(root).as_posix() not in pending:
            claimed.update(line.split("  ", 1)[1] for line in file.read_text().splitlines())
    result = {}
    for path in pending:
        file = root / path
        require(file.resolve(strict=True) == file and file.is_file(), "unsafe new shard")
        raw = file.read_bytes().decode()
        require(raw.endswith("\n"), "expected nonempty LF-terminated pins")
        lines = raw[:-1].split("\n")
        for line in lines:
            digest, sep, test = line.partition("  ")
            require(sep and inventory.get(test) == digest, f"invalid PHP release pin in {path}")
            require(test not in claimed, f"duplicate or overlapping pin in {path}: {test}")
            claimed.add(test)
        result[path] = len(lines)
    return result


def select(paths, manifests, pending=None):
    pending = pending or {}

    focused, pins, broad, vm, invalid = set(), set(), [], [], []
    json_change = bool(set(paths).intersection(FOCUS["upstream stdlib json-filter"]))
    for path in sorted(set(paths)):
        if path in pending:
            broad.append(path)
        elif path in REGISTRY:
            pins.add(REGISTRY[path])
        elif path.startswith("compatibility/") and path.endswith((".sha256", ".shards")):
            invalid.append(path)
        elif path in VM:
            vm.append(path)
        elif path.endswith((".md", ".mdx")):
            continue
        else:
            groups = [names for names, files in FOCUS.items() if path in files]
            owner = next((name for prefix, name in REGISTRY.items()
                          if path.startswith(prefix.rsplit("/", 1)[0] + "/")), None)
            if owner:
                focused.add(owner)
            elif groups:
                for group in groups:
                    focused.update(group.split())
            else:
                broad.append(path)
    if not paths:
        broad.append("empty merge diff")

    selected, skipped, cases = [], [], {}
    require(set(SMOKE) <= manifests["upstream"].keys(), "missing stable smoke case")
    for name, manifest in manifests.items():
        reasons = []
        if name == "upstream":
            reasons.append("stable smoke")
        if name in pins:
            reasons.append("changed manifest")
        if name in focused:
            reasons.append("focused path")
        if broad:
            reasons.append("shared or unknown input")
        if vm:
            reasons.append("VM input")
        if not reasons:
            skipped.append(dict(selection=name, reason="no matching input", excluded=len(manifest)))
            continue
        # Freeze order independently of file order, PR number and commit.
        ranked = sorted(manifest, key=lambda p: hashlib.sha256(p.encode()).digest())
        limit = 4 if broad or vm else 0
        if name in focused:
            limit = 16
        if name in pins:
            limit = len(manifest)
        sample = set(ranked[:limit])
        if json_change and name in evidence.LEGACY:
            sample.update(p for p in manifest if p.startswith("ext/json/"))
        if name == "upstream":
            sample.update(SMOKE)
        full = set(ranked[:1]) if broad or name in focused else set()
        full.update(sample & (EXCEPTIONS | set(SMOKE)))
        if name in pins:
            full = sample
        for path in sorted(sample):
            # Legacy overlap has one owner. A stronger request wins.
            case = cases.setdefault(path, dict(selection=name, sha256=manifest[path], embedded=False))
            case["embedded"] |= path in full
        selected.append(dict(selection=name, reason=", ".join(reasons), sampled=len(sample),
                             excluded=len(manifest) - len(sample)))
    for item in selected:
        owned = [c for c in cases.values() if c["selection"] == item["selection"]]
        item["planned"] = dict(run=len(owned), vm=len(owned),
                               embedded=sum(c["embedded"] for c in owned))
    for path, count in pending.items():
        skipped.append(dict(selection=NEW_SHARD.fullmatch(path)[1], reason="awaiting registration",
                            excluded=count))
    return dict(selected=selected, skipped=skipped, invalid_pins=invalid,
                broad_inputs=broad, vm_inputs=vm), cases


def batches(cases):
    yield "smoke", list(SMOKE)
    for embedded in (False, True):
        paths = [p for p, case in cases.items() if p not in SMOKE and case["embedded"] == embedded]
        if paths:
            yield "all" if embedded else "run-vm", paths


def digests(batch, paths):
    """Whether a batch needs complete transcript digests: a full batch with a COMPLETE_EVIDENCE path."""
    return batch != "run-vm" and bool(evidence.COMPLETE_EVIDENCE & set(paths))


def run(batch, paths, directory, revision, image, extra=(), stderr=None):
    command = [
        "docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534",
        "--tmpfs", "/tmp:exec,size=1g,mode=1777",
        "--mount", f"type=bind,source={directory},target=/cases,readonly",
        "-e", f"PHPC_COMPILER_REVISION={revision}", image,
        "sh", "-c", 'export PATH="$PHPC_EMBED_RUNTIME/bin:$PATH"; exec "$@"', "driver",
        "python3", "-B", "compatibility/phpt.py", "--php-src", "/cases",
        "--phpc", "/work/target/release/phpc", "--jobs", "2", "--timeout", "45", "--json",
    ]
    if batch != "run-vm":
        command.extend(["--baseline", "sdk", "--embedded"])
    if digests(batch, paths) and "--transcript-digests" not in extra:
        # A COMPLETE_EVIDENCE path is accepted only with complete transcript evidence.
        extra = ("--transcript-digests", *extra)
    command.extend(extra)
    proc = subprocess.run([*command, *paths], stdout=subprocess.PIPE, stderr=stderr)
    require(proc.returncode in (0, 1), "driver failed")
    report = evidence.decode(proc.stdout)
    counts = report["summary"]
    require(proc.returncode == int(bool(counts["FAIL"] or not counts["PASS"])), "wrong driver exit")
    return report


def check(report, batch, paths, cases, revision, identity):
    full = batch != "run-vm"
    require(full or not EXCEPTIONS & set(paths), "reviewed exception outside a full batch")
    # Digests exactly when the batch holds a COMPLETE_EVIDENCE path. validate() checks their shape.
    requested = digests(batch, paths)
    fields = evidence.REPORT_FIELDS | ({"transcript_digests"} if requested else set())
    rows = evidence.validate(report)
    require(report.keys() == (fields if full else fields - {"sdk"})
            and report["baseline"] == ("sdk" if full else "host")
            and report["version"] == reviewed.VERSION and report["compiler_revision"] == revision
            and report["jobs"] == 2 and report["timeout"] == 45
            and not any(report[k] for k in ("local", "files", "auto_extensions", "allow_unlimited_memory")),
            "unexpected driver profile or revision")
    require({p: r["sha256"] for p, r in rows.items()} == {p: cases[p]["sha256"] for p in paths},
            "different or missing PHPTs")
    if full:
        require(report["sdk"]["version"] == "phpc-8.4.29-linux-aarch64-v2"
                and report["runtime"]["os"] == "Linux"
                and report["runtime"]["machine"] in ("arm64", "aarch64"), "wrong SDK")
    for key in ("runtime", "phpc_sha256", "sdk") if full else ("runtime", "phpc_sha256"):
        require(identity[key] == report[key], "mixed compiler or runtime")
    results = []
    for path, row in rows.items():
        # The census classifier expects three modes for failed comparisons.
        # Two-mode failures always fail this gate. Never infer embedded behavior.
        outcome = ("driver_failure" if not full and row["status"] == "FAIL"
                   else evidence.classify(row))
        # Only a full batch binds the checked Linux SDK. A known failure,
        # expectation-only comparison or refusal also needs the digests that only
        # a requesting batch records. It keeps its outcome and modes.
        sdk = report["sdk"]["version"] if full else None
        results.append(dict(test=path, selection=cases[path]["selection"], outcome=outcome,
                            unexpected=not reviewed.accepted(row, outcome, sdk),
                            **{m: row.get(m) for m in evidence.MODES},
                            **(reviewed.known_evidence(row) if requested else {})))
    return results


def execute(data, repo, directory, image):
    revision = data["revision"]
    data["base"], data["head"], paths = changes(revision)
    data.update(changed=paths, reason="manifest or PHP inventory verification failed")
    manifests = reviewed.stage_cases(repo.resolve(strict=True), directory)
    directory.chmod(0o755)
    data["reason"] = "new shard pin validation failed"
    pending = awaiting_registration(set(paths) - REGISTRY.keys(), data["base"], revision, repo, manifests)
    plan, cases = select(paths, manifests, pending)
    data.update(plan)
    data["reason"] = "unsupported or unregistered pins"
    data["counts"]["selected"] = len(cases)
    require(not plan["invalid_pins"], f"unsupported or unregistered pins: {plan['invalid_pins']}")
    identity = None
    for batch, paths in batches(cases):
        data["reason"] = f"{batch} driver or evidence validation failed"
        start = time.monotonic()
        report = run(batch, paths, directory, revision, image)
        if batch == "smoke":
            identity = {k: report[k] for k in ("runtime", "phpc_sha256", "sdk")}
        results = check(report, batch, paths, cases, revision, identity)
        data["results"].extend(results)
        data["batches"].append(dict(name=batch, cases=len(paths), seconds=round(time.monotonic() - start, 3)))
        print(data["batches"][-1], flush=True)
    require(len(data["results"]) == len(cases) and {r["test"] for r in data["results"]} == cases.keys(),
            "incomplete targeted run")
    del data["reason"]
    data["status"] = "regression" if any(r["unexpected"] for r in data["results"]) else "ok"


def finish(data, seconds):
    rows = data["results"]
    data["counts"].update(reported=len(rows), unexpected=sum(r["unexpected"] for r in rows))
    data["outcomes"] = dict(Counter(r["outcome"] for r in rows))
    data["modes"] = {m: {s: sum(r[m] == s for r in rows) for s in ("PASS", "FAIL")}
                     for m in evidence.MODES}
    # A failed mode can mean a pack/link rejection before launch. Only
    # claim execution when the driver established a behavioral comparison.
    data["executed"] = {
        m: sum(r[m] == "PASS" or (r[m] == "FAIL" and r["outcome"] in
                                  ("comparison_failure", "expectation_only", "diagnostic_only")) for r in rows)
        for m in evidence.MODES
    }
    complete = data.get("status") != "error"
    data["timing"] = dict(seconds=round(seconds, 3), goal_seconds=600,
                          within_goal=seconds <= 600 if complete else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("php_src", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=float, default=time.time())
    parser.add_argument("--image", default="phpc-census")
    args = parser.parse_args()
    data = dict(schema=1, kind="targeted", revision=args.revision, status="error",
                selected=[], skipped=[], results=[], batches=[], counts=dict(selected=0),
                reason="expected tested two-parent merge")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            execute(data, args.php_src, Path(tmp).resolve(), args.image)
    finally:
        finish(data, time.time() - args.start)
        args.output.write_text(json.dumps(data, indent=2) + "\n")
        print(data["status"], data["counts"], data["timing"])
    return int(data["status"] != "ok")


if __name__ == "__main__":
    sys.exit(main())

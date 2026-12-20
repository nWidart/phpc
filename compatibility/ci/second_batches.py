"""Measure the twelve unregistered second batches together on one Linux ARM64 build.

The second-batch workflow calls `scope` and, when the tested merge changes
this probe while none of the batches is registered, `run`. `run` checks the
batches with the candidate tool's checks from #441, stages exactly their
1,507 PHPTs from the verified PHP release and runs each batch once in the
census runner's isolated container under the census scheduling policy, with
complete transcript digests from #447. It then checks every row against the
reviewed Linux exceptions (#458, #460) and runs the five truncated Zend
traces twice more, each time in a new container, with trace digests.

The public summary holds only validated identities, hashes, statuses, exit
codes, digests and counts. It never copies a driver reason, excerpt, path or
stderr. It never registers or credits a case and accepts no new exception:
each row keeps the outcome and acceptance the public census would give it.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "census" / "candidates"))
import candidates  # noqa: E402
import distributed  # noqa: E402
import reviewed  # noqa: E402
import targeted  # noqa: E402
from compare import digest, require, validate  # noqa: E402
from reviewed import VERSION, evidence  # noqa: E402

# Reviewed case counts and whole-manifest SHA-256 values, as each batch
# review states them. Never take them from the manifest itself.
BATCHES = {
    "zend-bugs-low-2": (160, "cd7f5c253148f59936e5fa409d2e4cc4765057d512f8491e701e5ee7ad32f5b5"),
    "zend-bugs-high-2": (160, "9e45da61711cfe281a66b9c2f4b39362363df9d34919dcba251c958999043fc3"),
    "array-extra-2": (123, "0d273fae7c543f5cc34957e7d5c87745ccaea4651c52f2b7a4a427312d599cd3"),
    "zend-direct-f-z-2": (160, "9dd65d14e40b5352318a6d937f3eb5777b1c1409d23ff1c82bdeba60e928796f"),
    "zend-type-declarations-2": (143, "e6bb7daa154eabe3000819ecf7650bfb8f0c64b71e068bab53ee645c809f808c"),
    "zend-features-a-m-2": (160, "50701f5ddcecfb4f5f4b31a69a5c11a3046cf94bb6c617222a75c8282a9ba38d"),
    "zend-features-n-z-2": (160, "86146ac91825fdc77aba8d0746ce7dbfe42d1a50ee7ee23c42691fb674863a7f"),
    "standard-values-2": (48, "2e44906b0a722adbf1ee4e7326a772185b242d9de525ea16450f78fb7a38d9fb"),
    "date-extra-2": (44, "740d447235520590d83b91ffe1480111ecc99e249ef09da4d12a85b63224aada"),
    "spl-extra-2": (29, "ab598d7eb524c2b42263741150764c9d492e9b83b33edc50f0c901afb2362fef"),
    "dom-extra-2": (160, "250602eac936f6215592c566671424e03e63bd53756bc6f972cdf92a2422c31e"),
    "core-extensions-2": (160, "baf203259ab80d14a89cea19399cfaa83d61a6869cdde0a574e94c5b9bee8eca"),
}
CASES = 1507
# The macOS review reports that #450 checked: outcomes, rows the public census
# would not accept, and the SHA-256 of the sorted per-path assignment
# (`path TAB outcome TAB unexpected LF`). Facts to compare against, never a verdict.
MACOS = {
    "zend-bugs-low-2": ({"pass": 148, "harness_error": 8, "expectation_only": 4},
                        {"harness_error": 8, "expectation_only": 4},
                        "343fd1f9ab17732c24c6c5363f03dded6acbfd0f3d2f24ca39bf8d316a00a837"),
    "zend-bugs-high-2": ({"pass": 140, "harness_error": 15, "expectation_only": 5},
                         {"harness_error": 15, "expectation_only": 5},
                         "4f84b733f9de1beb922a949868f4cf522bfce5b645744a1388ad4d423897fd8b"),
    "array-extra-2": ({"pass": 122, "expectation_only": 1}, {"expectation_only": 1},
                      "23bba000a608a8e9bfb5afaa8fad7c160388c7e99aca357d3a22922e5486d9c2"),
    "zend-direct-f-z-2": ({"pass": 110, "comparison_failure": 20, "expectation_only": 1, "harness_error": 29},
                          {"comparison_failure": 20, "expectation_only": 1, "harness_error": 29},
                          "a576381da301f9f3ab8e9a7cbce25211153da7ca4c88ea43a8b0533958ccad8c"),
    "zend-type-declarations-2": ({"pass": 28, "harness_error": 115}, {"harness_error": 115},
                                 "abb5bf077ffd8e2760c2af456922db8cfa59cb4e0851b40057a24434203ab877"),
    "zend-features-a-m-2": ({"pass": 142, "expectation_only": 3, "harness_error": 15},
                            {"expectation_only": 3, "harness_error": 15},
                            "6fab8858b55c8c2648a0e74d9e50c77067da070147bd956abdf77a2cc042c3e6"),
    "zend-features-n-z-2": ({"pass": 84, "harness_error": 75, "unsupported": 1},
                            {"harness_error": 75, "unsupported": 1},
                            "817fcd7187232c7fd4771e414826bfd83a89b3b2b9902ef1da3196816b8e3f81"),
    "standard-values-2": ({"pass": 45, "skip": 2, "expectation_only": 1}, {"skip": 2, "expectation_only": 1},
                          "680b11c04f48c800866a59711fb040676782d4a520217db71b9aa4e0f1724d9c"),
    "date-extra-2": ({"pass": 44}, {},
                     "e31b7586bf5dc942b7e107943325eb4c52ee06c9978c0f7a64cb9e961a1ac4f0"),
    "spl-extra-2": ({"pass": 27, "expectation_only": 1, "xfail": 1}, {"expectation_only": 1},
                    "b677c9fd62c3505a31e8b5a962c1029a12500e022886344989c3d3dc37fdf703"),
    "dom-extra-2": ({"pass": 158, "expectation_only": 1, "skip": 1}, {"expectation_only": 1, "skip": 1},
                    "879a540cd815957abb34ebd5a8e2d96b266d6bb0ab618b70f01d3325b9012fd3"),
    "core-extensions-2": ({"pass": 146, "diagnostic_only": 3, "expectation_only": 11}, {"expectation_only": 11},
                          "eecb4c238d1ad5e350bdb95857363f19ce07550cbfcba438ab137bdb7909b18b"),
}
# Only changes to the probe itself run it. Shared inputs stay with the census.
INPUTS = ("compatibility/ci/second_batches.py", "compatibility/ci/test_second_batches.py",
          ".github/workflows/second-batches.yml")
SDK = distributed.SDK
LANES = 2  # Two single-batch containers per runner, as in the distributed census.
STAGES = ("stock", *evidence.MODES)
STATUSES = ("PASS", "FAIL", "SKIP", "UNSUPPORTED")
REVISION = re.compile(r"[0-9a-f]{40}")
REASONS = {
    "setup": "release, manifest or batch verification failed",
    "stage": "staging failed",
    "driver": "driver failed",
    "evidence": "driver evidence failed validation",
    "identity": "mixed compiler, SDK or runtime identity",
}
BATCH_ERRORS = ("driver", "evidence", "identity")
# Summaries before #462 (the frozen #453 artifact) have schema 1: no link
# diagnostic, review or trace evidence. check_public still accepts them.
SCHEMA = 2
FROZEN_SCHEMA = 1
# Reviewed Linux exceptions each probe row is checked against, with the SDK.
REVIEWS = {
    "refusal": evidence.REFUSALS,
    "expectation": evidence.EXPECTATION_ONLY,
    "unexecuted": reviewed.LINUX_UNEXECUTED,
    "known_failure": evidence.KNOWN_FAILURES,
}
REVIEW_COUNTS = {"refusal": 257, "expectation": 23, "unexecuted": 4, "known_failure": 20}
# The five expectation-only traces whose stock and run output keeps a
# 15-byte cut of the staged file argument (#460), and how often to repeat them.
TRACES = tuple(sorted(evidence.UNREPEATABLE_EXPECTATIONS))
TRACE_BATCH = "zend-bugs-low-2"  # Its policy (1 job, 30 s) schedules the repeats.
TRACE_REPEATS = 2
# What every verified trace transcript must show, per stage: one cut staged
# argument in stock and run, none in the targets, which print the virtual path.
TRACE_SPANS = dict(stock=1, run=1, vm=0, embedded=0)


# The two functions below also run inside the census container, copied by
# trace_driver(). They may use only the standard library.
def trace_spans(stream, entry):
    """Byte spans of the staged file argument that PHP cut in verified stack trace frames.

    PHP prints a string argument longer than zend.exception_string_param_max_len
    (15 bytes by default) as its first 15 bytes and `...`. A span counts only
    when the frame's location is the staged entry itself or an internal call,
    and only as the error handler's file argument: the last string argument,
    followed by the integer line. Anything else stays as it is.
    """
    prefix = entry[:15]
    if len(entry) <= 15:
        return []
    frame = re.compile(rb"^#[0-9]+ (?:" + re.escape(entry) + rb"\([0-9]+\)|\[internal function\]): [^\n]*, '("
                       + re.escape(prefix) + rb")\.\.\.', [0-9]+\)$", re.M)
    return [match.span(1) for match in frame.finditer(stream)]


def trace_digest(outcome, base, test_sha256, stage, entry):
    """Hash one complete transcript like phpt.transcript_digest, also framing out verified cut arguments.

    Returns the digest and the number of spans. Each stream is cut at the
    verified spans, then every piece is split on the exact staging directory.
    Every piece is framed with its length, so any other byte difference,
    including a changed suffix or a cut argument outside a verified frame,
    changes the hash.
    """
    code, stdout, stderr = outcome
    marker, entry = os.fsencode(base), os.fsencode(entry)
    if not entry.startswith(marker + b"/"):
        raise ValueError("entry outside the staging directory")
    frame = [b"phpt-trace-transcript-v1", test_sha256.encode(), stage.encode(), b"%d" % code]
    spans = 0
    for stream in (stdout, stderr):
        cuts = [0, *[edge for span in trace_spans(stream, entry) for edge in span], len(stream)]
        pieces = [stream[cuts[i]:cuts[i + 1]] for i in range(0, len(cuts), 2)]
        spans += len(pieces) - 1
        frame.append(b"%d" % len(pieces))
        for piece in pieces:
            parts = piece.split(marker)
            frame.append(b"%d" % len(parts))
            frame.extend(parts)
    return hashlib.sha256(b"".join(b"%d:" % len(part) + part for part in frame)).hexdigest(), spans


# Runs the unchanged driver and records trace digests beside its own, only
# for the given PHPT hashes. The report gains one top-level field.
TRACE_GLUE = """
TESTS = json.loads(sys.argv[1])
traces = {}
original = phpt.transcript_digest


def recorded(outcome, base, test_sha256, stage):
    test = TESTS.get(test_sha256)
    if test is not None:
        entry = f"{base}/work/{Path(test).with_suffix('.php')}"
        value, spans = trace_digest(outcome, base, test_sha256, stage, entry)
        traces.setdefault(test, {})[stage] = dict(sha256=value, spans=spans)
    return original(outcome, base, test_sha256, stage)


phpt.transcript_digest = recorded
sys.argv = ["compatibility/phpt.py", *sys.argv[2:]]
out = io.StringIO()
with redirect_stdout(out):
    code = phpt.main()
report = json.loads(out.getvalue())
report["trace_transcripts"] = traces
print(json.dumps(report, indent=2))
sys.exit(code)
"""


def trace_driver(tests):
    """Driver arguments for the trace repeats: `-c` with the copied functions, then the hash map."""
    source = "\n".join([
        "import hashlib, io, json, os, re, sys",
        "from contextlib import redirect_stdout",
        "from pathlib import Path",
        "from compatibility import phpt",
        inspect.getsource(trace_spans), inspect.getsource(trace_digest), TRACE_GLUE])
    return ("-c", source, json.dumps(tests, sort_keys=True))


def relevant(paths):
    """The changed paths that should trigger the probe."""
    return sorted(set(paths) & set(INPUTS))


def scope(paths, registry=None):
    """Decide whether to run. Partial registration is an error, never a skip."""
    registry = evidence.SELECTIONS if registry is None else registry
    registered = [name for name in BATCHES if name in registry]
    require(not registered or len(registered) == len(BATCHES), "some second batches are registered")
    if registered:
        return False, "registered"
    return (True, "probe-input") if relevant(paths) else (False, "no-probe-input")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def policies(root=targeted.ROOT):
    shards = root / "compatibility" / "shards"
    return {name: candidates.batch_policy(name, shards / name / f"php-{VERSION}.sha256", str(size), sha256)
            for name, (size, sha256) in BATCHES.items()}


def verify(repo, batches):
    """The #441 checks, then the exact reviewed manifests. Registers nothing."""
    pins, claimed, pool = candidates.collect(repo)
    require(candidates.summary(pins, claimed, pool)
            == (candidates.HERE / f"php-{VERSION}.candidates").read_bytes(), "candidates differ from frozen")
    candidates.consume(pins, pool, batches)
    manifests = {name: evidence.reviewed(name, VERSION, pins, policy) for name, policy in batches.items()}
    require(sum(map(len, manifests.values())) == CASES, "unexpected batch size")
    return manifests


def stage(repo, directory, manifests):
    """Copy exactly the batch PHPTs and their reviewed external sources, checked against the release."""
    repo = repo.resolve(strict=True)
    cases = {path: digest for manifest in manifests.values() for path, digest in manifest.items()}
    require(len(cases) == CASES, "unexpected batch cases")
    files = dict(cases)
    for name in cases.keys() & evidence.EXTERNAL_SOURCES.keys():
        external = evidence.external_source(name)
        require(cases[name] == external.phpt_sha256
                and evidence.release_digest(repo, VERSION, external.path) == external.sha256,
                "external source differs from release")
        files[external.path] = external.sha256
    for name, expected in files.items():
        source = repo / name
        require(source.resolve(strict=True) == source and source.is_file(), "unsafe path")
        data = source.read_bytes()
        require(hashlib.sha256(data).hexdigest() == expected, "changed PHPT")
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o644)
    for path in [directory, *directory.rglob("*")]:
        if path.is_dir():
            path.chmod(0o755)


def identity(report, revision):
    """Validate and copy only the compiler, SDK and runtime identity."""
    sdk, runtime = report["sdk"], report["runtime"]
    require(report["compiler_revision"] == revision and sdk["version"] == SDK and runtime["os"] == "Linux"
            and runtime["machine"] in ("arm64", "aarch64"), "wrong revision, SDK or platform")
    return dict(compiler_revision=revision, phpc_sha256=report["phpc_sha256"],
                sdk={k: sdk[k] for k in ("version", "libphpc_sha256", "registry_sha256", "producer_sha256")},
                sdk_fingerprint=fingerprint(sdk),
                runtime=dict(version=runtime["version"], os=runtime["os"], machine=runtime["machine"],
                             php_sha256=runtime["php_sha256"]))


def review_of(path):
    """The reviewed Linux exception a path belongs to, if any."""
    return next((name for name, table in REVIEWS.items() if path in table), None)


def verified(row, outcome, review):
    """Whether a private row reproduces its reviewed Linux exception exactly, checked with the SDK.

    The census gates apply the same functions. Here the answer is evidence
    only: the row keeps its outcome, its frozen acceptance and no credit.
    """
    if review == "refusal":
        # Complete stock, pack and link equality and the pinned digests.
        return evidence.refusal(row, outcome, SDK)
    if review == "expectation":
        return evidence.pattern_only(row, outcome, SDK)
    if review == "known_failure":
        return evidence.known_failure(row, outcome, SDK)
    if review == "unexecuted":
        return reviewed.LINUX_UNEXECUTED[row["test"]][0] == outcome and reviewed.accepted(row, outcome, SDK)
    return False


def sanitize(name, raw, expected, policy, revision):
    """Validate one private report as the census would and keep public fields only."""
    report = evidence.decode(raw)
    # The digests are opt-in driver evidence the census report schema omits.
    require(isinstance(report, dict) and report.get("transcript_digests") is True, "missing digests")
    validate(report)
    digests = {row["test"]: row.get("transcripts", {}) for row in report["results"]}
    plain = {k: v for k, v in report.items() if k != "transcript_digests"}
    plain["results"] = [{k: v for k, v in row.items() if k != "transcripts"} for row in report["results"]]
    rows = evidence.validate_report(plain, name, VERSION, expected, policy)
    require(plain["compiler_revision"] == revision and plain["jobs"] == policy.jobs[0],
            "unexpected revision or scheduling policy")
    cases = []
    for path in sorted(rows):
        row = rows[path]
        outcome = evidence.classify(row)
        observed = digests[path]
        review = review_of(path)
        cases.append(dict(
            test=path, batch=name, sha256=row["sha256"], status=row["status"], verdict=row.get("verdict"),
            outcome=outcome, unexpected=not reviewed.accepted(row, outcome),
            modes={m: row.get(m) for m in evidence.MODES}, stock_exit=row.get("stock_exit"),
            pack_diagnostic=row.get("pack_diagnostic"), link_diagnostic=row.get("link_diagnostic"),
            source_sha256=row.get("source_sha256"),
            expectations={m: row.get("expectations", {}).get(m) for m in evidence.MODES},
            stock_expectation=row.get("stock_expectation"), xfail="xfail" in row,
            transcripts={s: observed.get(s) for s in STAGES}, review=review,
            verified=verified(dict(row, transcripts=observed), outcome, review), row_sha256=fingerprint(row)))
    return identity(plain, revision), cases


TRACE_FIELDS = ("test", "sha256", "status", "verdict", "outcome", "modes", "stock_exit", "expectations",
                "transcripts")


def sanitize_traces(raw, expected, policy, revision):
    """Validate one trace repeat like a batch, then keep its trace digests and span counts."""
    report = evidence.decode(raw)
    require(isinstance(report, dict), "invalid report")
    traces = report.pop("trace_transcripts", None)
    ident, cases = sanitize(TRACE_BATCH, json.dumps(report).encode(), expected, policy, revision)
    require(isinstance(traces, dict) and set(traces) <= set(expected), "invalid trace digests")
    result = []
    for case in cases:
        recorded = traces.get(case["test"], {})
        # The driver hashed exactly the stages that ran. Each has one trace digest too.
        require(isinstance(recorded, dict)
                and set(recorded) == {s for s in STAGES if case["transcripts"][s] is not None}
                and all(isinstance(v, dict) and list(v) == ["sha256", "spans"] and digest(v["sha256"])
                        and type(v["spans"]) is int and v["spans"] >= 0 for v in recorded.values()),
                "invalid trace digests")
        result.append(dict({k: case[k] for k in TRACE_FIELDS},
                           traces={s: recorded[s]["sha256"] if s in recorded else None for s in STAGES},
                           spans={s: recorded[s]["spans"] if s in recorded else None for s in STAGES},
                           row_sha256=case["row_sha256"]))
    return ident, result


def assignment(cases):
    lines = "".join(f"{c['test']}\t{c['outcome']}\t{int(c['unexpected'])}\n" for c in sorted(
        cases, key=lambda c: c["test"]))
    return hashlib.sha256(lines.encode()).hexdigest()


def outcome_counts(cases, unexpected=False):
    return {o: sum(c["outcome"] == o and (c["unexpected"] or not unexpected) for c in cases)
            for o in evidence.OUTCOMES}


def exact_trace(case, main):
    """One repeat reproduced the probe's row and holds complete trace evidence with one verified cut per stage."""
    return (case["sha256"] == main["sha256"] and case["outcome"] == main["outcome"] == "expectation_only"
            and case["status"] == main["status"] == "FAIL" and case["verdict"] == "EXPECTATION_MATCH"
            and case["stock_exit"] == main["stock_exit"] == 255
            and case["modes"] == main["modes"] == dict(run="PASS", vm="FAIL", embedded="FAIL")
            and case["expectations"] == main["expectations"] == dict(run=None, vm="MATCH", embedded="MATCH")
            # The targets print the virtual path, so their plain digests must repeat as they are.
            and all(case["transcripts"][s] == main["transcripts"][s] for s in ("vm", "embedded"))
            and all(case["traces"][s] is not None for s in STAGES) and case["spans"] == TRACE_SPANS)


def repeated(path, cases, runs):
    """True when every independent repeat reproduced the probe's row and the same trace digests."""
    main = next((c for c in cases if c["test"] == path), None)
    if main is None or len(runs) != TRACE_REPEATS or any(run["status"] != "ok" for run in runs):
        return False
    seen = [next(c for c in run["cases"] if c["test"] == path) for run in runs]
    return all(exact_trace(case, main) for case in seen) and all(case["traces"] == seen[0]["traces"]
                                                                  for case in seen)


def summarize(data):
    """Derive every count and comparison from the public cases."""
    cases = data["cases"]
    for name, batch in data["batches"].items():
        own = [c for c in cases if c["batch"] == name]
        outcomes, unexpected, pinned = MACOS[name]
        macos = dict(outcomes={o: outcomes.get(o, 0) for o in evidence.OUTCOMES},
                     unexpected={o: unexpected.get(o, 0) for o in evidence.OUTCOMES}, assignment_sha256=pinned)
        batch.update(cases=len(own), outcomes=outcome_counts(own), unexpected=outcome_counts(own, True),
                     assignment_sha256=assignment(own) if own else None, macos=macos)
        batch["matches_macos"] = None if batch["status"] != "ok" else dict(
            outcomes=batch["outcomes"] == macos["outcomes"], unexpected=batch["unexpected"] == macos["unexpected"],
            assignment=batch["assignment_sha256"] == pinned)

    def diagnostic(key):
        return {o: sum(c["outcome"] == o and c["unexpected"] and c[key] == "MATCH" for c in cases)
                for o in evidence.OUTCOMES}

    counts = dict(cases=len(cases), outcomes=outcome_counts(cases), unexpected=outcome_counts(cases, True),
                  pack_match=diagnostic("pack_diagnostic"))
    if data["schema"] == SCHEMA:
        counts["link_match"] = diagnostic("link_diagnostic")
    counts.update(
        status={s: sum(c["status"] == s for c in cases) for s in STATUSES},
        modes={m: {s: sum(c["modes"][m] == s for c in cases) for s in ("PASS", "FAIL")} for m in evidence.MODES},
        digests={s: sum(c["transcripts"][s] is not None for c in cases) for s in STAGES},
        strict_pass=sum(c["outcome"] == "pass" for c in cases), credited=0,
    )
    data["counts"] = counts
    complete = {b["status"] for b in data["batches"].values()} == {"ok"} and len(cases) == CASES
    if data["schema"] == SCHEMA:
        traces = data["traces"]
        traces["repeated"] = {path: repeated(path, cases, traces["runs"]) for path in TRACES}
        data["review"] = {name: dict(cases=sum(c["review"] == name for c in cases),
                                     verified=sum(c["review"] == name and c["verified"] for c in cases))
                          for name in REVIEWS}
        data["review"]["trace"] = dict(cases=sum(c["test"] in TRACES for c in cases),
                                       verified=sum(traces["repeated"].values()))
        complete = complete and all(run["status"] == "ok" for run in traces["runs"])
    data["status"] = "complete" if complete else "incomplete"


def exact(value, keys, where):
    require(isinstance(value, dict) and list(value) == list(keys), f"invalid {where} fields")


def public_verified(case):
    """Recheck a verified row from its public fields: the reviewed hash, outcome, modes and digests."""
    path, transcripts, review = case["test"], case["transcripts"], case["review"]
    pin = REVIEWS[review][path]
    targets = (case["modes"] == dict(run="PASS", vm="FAIL", embedded="FAIL") and case["status"] == "FAIL"
               and case["source_sha256"] is None and not case["xfail"] and case["stock_expectation"] is None)
    if review == "refusal":
        return (targets and case["outcome"] == "harness_error" and case["verdict"] == "FAIL"
                and case["sha256"] == pin.phpt_sha256 and case["stock_exit"] == 255
                and set(case["expectations"].values()) == {None}
                and evidence.refused_evidence(path, transcripts, dict(pack=case["pack_diagnostic"],
                                                                     link=case["link_diagnostic"])))
    if review == "expectation":
        return (targets and case["outcome"] == "expectation_only" and case["verdict"] == "EXPECTATION_MATCH"
                and case["sha256"] == pin.phpt_sha256 and case["stock_exit"] == pin.stock_exit
                and case["expectations"] == dict(run=None, vm="MATCH", embedded="MATCH")
                and case["pack_diagnostic"] is None and case["link_diagnostic"] is None
                and evidence.pattern_transcripts(path, transcripts))
    if review == "known_failure":
        return (targets and case["outcome"] == "comparison_failure" and case["verdict"] == "FAIL"
                and case["sha256"] == pin.phpt_sha256 and case["stock_exit"] == 0
                and case["pack_diagnostic"] is None and case["link_diagnostic"] is None
                and evidence.known_transcripts(path, transcripts))
    # An unexecuted row holds only these fields. Its hash proves the reviewed reason.
    outcome, reason = pin
    return (case["outcome"] == outcome and case["status"] == outcome.upper()
            and set(case["modes"].values()) == {None}
            and fingerprint(dict(test=path, sha256=case["sha256"], status=case["status"], verdict=case["verdict"],
                                 reason=reason)) == case["row_sha256"])


def check_values(case, expected):
    """Typed values shared by probe rows and trace repeats."""
    require(case["sha256"] == expected and case["status"] in STATUSES
            and (case["verdict"] is None or isinstance(case["verdict"], str)
                 and re.fullmatch("[A-Z_]{2,32}", case["verdict"]))
            and case["outcome"] in evidence.OUTCOMES
            and (case["stock_exit"] is None or type(case["stock_exit"]) is int and 0 <= case["stock_exit"] <= 255)
            and all(v in (None, "PASS", "FAIL") for v in case["modes"].values())
            and all(v in (None, "MATCH", "DIFFER") for v in case["expectations"].values())
            and all(v is None or digest(v) for v in case["transcripts"].values()) and digest(case["row_sha256"]),
            "invalid case")


def check_case(case, expected, schema=SCHEMA):
    fields = ["test", "batch", "sha256", "status", "verdict", "outcome", "unexpected", "modes", "stock_exit",
              "pack_diagnostic", "source_sha256", "expectations", "stock_expectation", "xfail", "transcripts",
              "row_sha256"]
    if schema == SCHEMA:
        fields.insert(fields.index("source_sha256"), "link_diagnostic")
        fields[-1:-1] = ["review", "verified"]
    exact(case, fields, "case")
    for key, keys in (("modes", evidence.MODES), ("expectations", evidence.MODES), ("transcripts", STAGES)):
        exact(case[key], keys, f"case {key}")
    modes = case["modes"]
    executed = case["stock_exit"] is not None
    check_values(case, expected)
    require(type(case["unexpected"]) is bool and case["pack_diagnostic"] in (None, "MATCH", "DIFFER")
            # Only a reviewed FILE_EXTERNAL case records a source, and only its exact hash.
            and case["source_sha256"] == (evidence.EXTERNAL_SOURCES[case["test"]].sha256
                                          if case["test"] in evidence.EXTERNAL_SOURCES else None)
            and case["stock_expectation"] in (None, "MATCH", "DIFFER") and type(case["xfail"]) is bool,
            "invalid case")
    # Recheck what the census and driver require, never trust it as given.
    require(all(v in ("PASS", "FAIL") for v in modes.values()) if executed
            else set(modes.values()) == {None} and case["pack_diagnostic"] is None, "invalid mode evidence")
    require(case["status"] != "PASS" or set(modes.values()) == {"PASS"}, "inconsistent pass")
    require("FAIL" not in modes.values() or case["status"] == "FAIL", "inconsistent failure")
    require(all(case["transcripts"][m] is not None for m in evidence.MODES if modes[m] == "PASS")
            and (not executed or case["transcripts"]["stock"] is not None)
            and (executed or all(case["transcripts"][m] is None for m in evidence.MODES))
            and (case["pack_diagnostic"] is None or case["transcripts"]["vm"] is None), "invalid digests")
    if schema == SCHEMA:
        review = review_of(case["test"])
        link = case["link_diagnostic"]
        require(link in (None, "MATCH", "DIFFER")
                and (link is None or modes["embedded"] == "FAIL" and case["transcripts"]["embedded"] is None),
                "invalid link evidence")
        require(case["review"] == review and type(case["verified"]) is bool and (review or not case["verified"])
                and (not case["verified"] or public_verified(case)), "invalid review evidence")
    distributed.validate_row(case["test"], dict(outcome=case["outcome"], unexpected=case["unexpected"],
                                                row_sha256=case["row_sha256"], **modes))


def check_trace_case(case, expected):
    exact(case, [*TRACE_FIELDS, "traces", "spans", "row_sha256"], "trace case")
    for key in ("modes", "expectations", "transcripts", "traces", "spans"):
        exact(case[key], evidence.MODES if key in ("modes", "expectations") else STAGES, f"trace case {key}")
    check_values(case, expected)
    require(all((case["traces"][s] is None) == (case["transcripts"][s] is None)
                and (case["spans"][s] is None) == (case["traces"][s] is None)
                and (case["traces"][s] is None or digest(case["traces"][s]))
                and (case["spans"][s] is None or type(case["spans"][s]) is int and case["spans"][s] >= 0)
                for s in STAGES), "invalid trace evidence")


def error_batches():
    return {n: dict(size=s, manifest_sha256=h, status="error", seconds=None) for n, (s, h) in BATCHES.items()}


def no_traces():
    return dict(tests=list(TRACES), runs=[], repeated={})


def check_public(data, root=targeted.ROOT):
    """Strict schema check for the published summary: fixed keys and typed values only.

    Schema 1 is the frozen #453 artifact. Schema 2 adds link diagnostics,
    the review of every reviewed Linux exception and the trace repeats.
    """
    schema = data.get("schema") if isinstance(data, dict) else None
    require(schema in (FROZEN_SCHEMA, SCHEMA), "unknown schema")
    top = ["schema", "kind", "revision", "status", "scope", "php_release", "policy", "identity", "credit",
           "registered", "batches", "cases", "counts", "seconds"]
    policy = dict(jobs=1, timeout=30, lanes=LANES, transcript_digests=True)
    if schema == SCHEMA:
        top[top.index("counts"):top.index("counts")] = ["traces", "review"]
        policy["trace_repeats"] = TRACE_REPEATS
    if data.get("status") == "error":
        top.insert(4, "reason")
    exact(data, top, "summary")
    require(data["kind"] == "second-batch-probe" and data["credit"] == "none"
            and data["registered"] is False and data["status"] in ("complete", "incomplete", "error")
            and isinstance(data["revision"], str) and REVISION.fullmatch(data["revision"])
            and data["php_release"] == dict(tag="php-" + VERSION, commit=evidence.RELEASES[VERSION][0])
            and data["policy"] == policy
            and isinstance(data["scope"], list) and set(data["scope"]) <= set(INPUTS)
            and data["scope"] == sorted(set(data["scope"]))
            and type(data["seconds"]) in (int, float) and data["seconds"] >= 0, "invalid summary")
    if data["status"] == "error":
        require(data["reason"] in REASONS and data["identity"] is None and data["cases"] == []
                and data["counts"] == dict(cases=0) and data["batches"] == error_batches()
                and list(data["batches"]) == list(BATCHES)
                and (schema == FROZEN_SCHEMA or data["traces"] == no_traces() and data["review"] is None),
                "invalid error summary")
        return data
    ident = data["identity"]
    exact(ident, ["compiler_revision", "phpc_sha256", "sdk", "sdk_fingerprint", "runtime"], "identity")
    exact(ident["sdk"], ["version", "libphpc_sha256", "registry_sha256", "producer_sha256"], "SDK")
    exact(ident["runtime"], ["version", "os", "machine", "php_sha256"], "runtime")
    require(ident["compiler_revision"] == data["revision"] and digest(ident["phpc_sha256"])
            and ident["sdk"]["version"] == SDK and digest(ident["sdk_fingerprint"])
            and all(digest(ident["sdk"][k]) for k in ("libphpc_sha256", "registry_sha256", "producer_sha256"))
            and ident["runtime"]["version"] == VERSION and ident["runtime"]["os"] == "Linux"
            and ident["runtime"]["machine"] in ("arm64", "aarch64") and digest(ident["runtime"]["php_sha256"]),
            "invalid identity")
    require(isinstance(data["batches"], dict) and list(data["batches"]) == list(BATCHES), "invalid batches")
    manifests = {}
    for name, batch in data["batches"].items():
        exact(batch, ["size", "manifest_sha256", "status", "seconds", "cases", "outcomes", "unexpected",
                      "assignment_sha256", "macos", "matches_macos"], f"{name} batch")
        require(batch["size"] == BATCHES[name][0] and batch["manifest_sha256"] == BATCHES[name][1]
                and batch["status"] in ("ok", *BATCH_ERRORS)
                and (batch["seconds"] is None or type(batch["seconds"]) in (int, float) and batch["seconds"] >= 0),
                f"invalid {name} batch")
        raw = (root / "compatibility" / "shards" / name / f"php-{VERSION}.sha256").read_bytes()
        require(hashlib.sha256(raw).hexdigest() == BATCHES[name][1], "changed manifest")
        manifests[name] = dict(line.split("  ", 1)[::-1] for line in raw.decode().splitlines())
    cases = data["cases"]
    require(isinstance(cases, list), "invalid cases")
    names = [c.get("test") if isinstance(c, dict) else None for c in cases]
    measured = [n for n, b in data["batches"].items() if b["status"] == "ok"]
    require(names == sorted(p for n in measured for p in manifests[n]), "cases differ from the measured batches")
    for case in cases:
        batch = case.get("batch")
        require(batch in measured and case["test"] in manifests[batch], "case outside its batch")
        check_case(case, manifests[batch][case["test"]], schema)
    rebuilt = json.loads(json.dumps(dict(data, counts=None)))
    for batch in rebuilt["batches"].values():
        for key in ("cases", "outcomes", "unexpected", "assignment_sha256", "macos", "matches_macos"):
            batch.pop(key)
    if schema == SCHEMA:
        pins = {path: sha256 for manifest in manifests.values() for path, sha256 in manifest.items()}
        traces = data["traces"]
        exact(traces, ["tests", "runs", "repeated"], "traces")
        require(traces["tests"] == list(TRACES) and isinstance(traces["runs"], list)
                and len(traces["runs"]) == TRACE_REPEATS, "invalid traces")
        for run in traces["runs"]:
            exact(run, ["status", "seconds", "cases"], "trace run")
            require(run["status"] in ("ok", *BATCH_ERRORS)
                    and (run["seconds"] is None or type(run["seconds"]) in (int, float) and run["seconds"] >= 0)
                    and isinstance(run["cases"], list)
                    and [c.get("test") if isinstance(c, dict) else None for c in run["cases"]]
                    == (list(TRACES) if run["status"] == "ok" else []), "invalid trace run")
            for case in run["cases"]:
                check_trace_case(case, pins[case["test"]])
        rebuilt["review"] = rebuilt["traces"]["repeated"] = None
    summarize(rebuilt)
    require(rebuilt == json.loads(json.dumps(data)), "inconsistent counts")
    require(data["counts"]["credited"] == 0, "the probe confers no credit")
    return data


def measure(name, paths, directory, revision, policy, expected, image_runner, trace=False):
    """Run and sanitize one batch or trace repeat. Returns (status, seconds, identity, cases)."""
    start = time.monotonic()
    options = dict(policy=policy, extra=("--transcript-digests",), stderr=subprocess.DEVNULL)
    if trace:
        options["driver"] = trace_driver({expected[path]: path for path in paths})
    try:
        # Driver stderr can carry raw transcripts and paths. Keep it out of the job log.
        raw = image_runner(name, paths, directory, revision, **options)
    except Exception:  # noqa: BLE001 - messages can quote paths; keep a fixed code
        return "driver", round(time.monotonic() - start, 3), None, []
    try:
        if trace:
            ident, cases = sanitize_traces(raw, expected, policy, revision)
        else:
            ident, cases = sanitize(name, raw, expected, policy, revision)
    except Exception:  # noqa: BLE001
        return "evidence", round(time.monotonic() - start, 3), None, []
    return "ok", round(time.monotonic() - start, 3), ident, cases


def execute(data, repo, directory, runner=reviewed.run_selection):
    data["reason"] = "setup"
    batches = policies()
    manifests = verify(repo, batches)
    data["reason"] = "stage"
    stage(repo, directory, manifests)
    del data["reason"]
    pins = {path: sha256 for manifest in manifests.values() for path, sha256 in manifest.items()}
    traced = {path: pins[path] for path in TRACES}
    # Longest batches first, two at a time. Results keep the fixed batch order.
    # Then each trace repeat runs alone in a new container and staging directory.
    order = sorted(BATCHES, key=lambda n: (-len(manifests[n]), list(BATCHES).index(n)))
    with ThreadPoolExecutor(max_workers=LANES) as pool:
        jobs = {name: pool.submit(measure, name, sorted(manifests[name]), directory, data["revision"],
                                  batches[name], manifests[name], runner) for name in order}
        repeats = [pool.submit(measure, "traces", list(TRACES), directory, data["revision"], batches[TRACE_BATCH],
                               traced, runner, True) for _ in range(TRACE_REPEATS)]
        results = {name: jobs[name].result() for name in BATCHES}
        repeats = [job.result() for job in repeats]
    ident = next((r[2] for r in results.values() if r[0] == "ok"), None)
    for name, (status, seconds, other, cases) in results.items():
        if status == "ok" and other != ident:
            status, cases = "identity", []
        data["batches"][name].update(status=status, seconds=seconds)
        data["cases"].extend(cases)
        print(f"{name}: {status} {len(cases)} cases {seconds} s", flush=True)
    for index, (status, seconds, other, cases) in enumerate(repeats, 1):
        if status == "ok" and other != ident:
            status, cases = "identity", []
        data["traces"]["runs"].append(dict(status=status, seconds=seconds, cases=cases))
        print(f"trace repeat {index}: {status} {len(cases)} cases {seconds} s", flush=True)
    data["identity"] = ident
    data["cases"].sort(key=lambda c: c["test"])
    if ident is None:
        data["reason"] = "driver" if all(r[0] == "driver" for r in results.values()) else "evidence"
        raise ValueError("no batch produced evidence")
    summarize(data)


def initial(revision, paths):
    return dict(schema=SCHEMA, kind="second-batch-probe", revision=revision, status="error", reason="setup",
                scope=relevant(paths),
                php_release=dict(tag="php-" + VERSION, commit=evidence.RELEASES[VERSION][0]),
                policy=dict(jobs=1, timeout=30, lanes=LANES, transcript_digests=True, trace_repeats=TRACE_REPEATS),
                identity=None, credit="none", registered=False, batches=error_batches(),
                cases=[], traces=no_traces(), review=None, counts=dict(cases=0))


def errored(data):
    data.update(status="error", identity=None, cases=[], counts=dict(cases=0), batches=error_batches(),
                traces=no_traces(), review=None)
    data.setdefault("reason", "evidence")
    keys = ["schema", "kind", "revision", "status", "reason", "scope", "php_release", "policy", "identity",
            "credit", "registered", "batches", "cases", "traces", "review", "counts"]
    return {k: data[k] for k in keys}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    decide = commands.add_parser("scope", help="print run and reason outputs for the tested merge")
    decide.add_argument("revision")
    run = commands.add_parser("run", help="run the probe and write the public summary")
    run.add_argument("php_src", type=Path)
    run.add_argument("revision")
    run.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "scope":
        _, _, paths = targeted.changes(args.revision)
        go, reason = scope(paths)
        print(f"run={'true' if go else 'false'}\nreason={reason}")
        return 0
    start = time.monotonic()
    data = initial(args.revision, [])
    try:
        _, _, paths = targeted.changes(args.revision)
        data["scope"] = relevant(paths)
        require(scope(paths)[0], "out of scope")
        with tempfile.TemporaryDirectory() as tmp:
            execute(data, args.php_src, Path(tmp).resolve())
        check_public(dict(data, seconds=0))
    except Exception:  # noqa: BLE001 - any failure becomes a fixed, sanitized reason
        # Messages can quote paths or output. Log and publish the fixed reason only.
        data = errored(data)
        print(f"second-batch probe error: {REASONS[data['reason']]}", file=sys.stderr)
    data["seconds"] = round(time.monotonic() - start, 3)
    check_public(data)
    args.output.write_text(json.dumps(data, indent=2) + "\n")
    print(data["status"], json.dumps(data["counts"]))
    for name, batch in data["batches"].items():
        print(name, batch["status"], json.dumps(batch.get("matches_macos")))
    print("review", json.dumps(data["review"]))
    print("trace repeats", json.dumps(data["traces"]["repeated"]))
    return int(data["status"] != "complete")

if __name__ == "__main__":
    sys.exit(main())

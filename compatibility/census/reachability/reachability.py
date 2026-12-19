"""Assign every PHP 8.4.29 PHPT one verification path without running any test.

Reads pinned Git blobs, the census registry and sanitized baseline counts.
Never checks out files, invokes PHP, runs a PHPT section or changes a score.
The output is a plan: only imported reports change the census.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
COMPAT = HERE.parents[1]
sys.path[:0] = [str(COMPAT / "census"), str(COMPAT / "census/candidates"), str(COMPAT)]
import candidates  # noqa: E402
import evidence  # noqa: E402
import inventory  # noqa: E402
import phpt  # noqa: E402

VERSION = "8.4.29"
BASELINE = HERE / "baseline.json"
SHARDS = COMPAT / "shards"
BATCH = 160  # most cases one assigned scope review may pin
OUTCOMES = ("pass", "expectation_only", "harness_error")
REPORTED = ("pass", "expectation_only", "compile_diagnostic", "unsupported")

# Blocker categories from cheapest to most expensive to remove. A blocked
# candidate belongs to the most expensive category among its reasons, so the
# running total says what becomes reviewable once every cheaper one is fixed.
CATEGORIES = ("driver-header", "driver-section", "driver-parse", "env", "ini",
              "test-extension", "library-extension", "sapi", "service", "platform")
# run-tests.php starts a section only on lines matching /^--([_A-Z]+)--/.
RUN_TESTS_SECTION = re.compile(r"[_A-Z]+")
# Sections that describe a web request or another SAPI, not a CLI program.
REQUEST_SECTIONS = frozenset("""
    POST POST_RAW GET COOKIE EXPECTHEADERS CGI GZIP_POST DEFLATE_POST PHPDBG
""".split())
PLATFORM = frozenset({"com_dotnet"})  # Windows only
SERVICE = frozenset("""
    mysqli mysqlnd pdo_mysql pgsql pdo_pgsql pdo_dblib pdo_firebird pdo_odbc odbc
    ldap snmp imap
""".split())  # need a database, directory or network server
TEST_ONLY = frozenset({"zend_test", "dl_test", "skeleton", "%extname%"})
# Review flags from the most to the least environment-dependent. A review
# candidate takes the first flag it has, else `sections`.
ENVIRONMENT = ("network", "process", "stdio", "filesystem", "include", "clock", "random", "memory")

DIAGNOSTIC = re.compile(rb"^(?:PHP )?(Fatal error|Parse error|Deprecated|Warning|Notice"
                        rb"|Strict Standards)(?:\s*\(.*?\))?: (.*)$")
RUNTIME_ONLY = (b"Uncaught", b"Allowed memory", b"Maximum execution")


class Case(NamedTuple):
    path: str
    tier: str
    reasons: tuple
    signal: bool


def category(reason):
    kind, _, name = reason.partition(":")
    if kind == "extension":
        return ("platform" if name in PLATFORM else "service" if name in SERVICE
                else "test-extension" if name in TEST_ONLY else "library-extension")
    if kind == "sapi" or kind == "unsupported-section" and name in REQUEST_SECTIONS:
        return "sapi"
    if kind == "unsupported-section":
        return "driver-section" if RUN_TESTS_SECTION.fullmatch(name) else "driver-header"
    if kind == "driver":
        return "driver-parse"
    if kind in ("ini", "env"):
        return kind
    raise ValueError(f"unknown blocker {reason}")


def primary(reasons):
    return max((category(reason) for reason in reasons), key=CATEGORIES.index)


def environment(reasons):
    return next((flag for flag in ENVIRONMENT if flag in reasons), "sections")


def compile_signal(data):
    """True when the whole expectation is diagnostics ending in a fatal or parse error.

    A superset of compile-time rejections: class linking at run time gives
    the same output and can still pass. Calibrated against measured paths.
    """
    try:
        sections = phpt.parse(data)
    except phpt.Unsupported:
        return False
    expected = next((sections[key] for key in ("EXPECT", "EXPECTF", "EXPECTREGEX")
                     if key in sections), b"")
    lines = [line for line in expected.strip().splitlines() if line.strip()]
    matches = [DIAGNOSTIC.match(line) for line in lines]
    return bool(lines) and all(matches) and matches[-1][1] in (b"Fatal error", b"Parse error") \
        and not any(marker in matches[-1][2] for marker in RUNTIME_ONLY)


def load_baseline(path=BASELINE):
    baseline = json.loads(path.read_bytes(), object_pairs_hook=evidence.unique)
    certificate = baseline["certificate"]
    counts = certificate["counts"]
    evidence.require(baseline["version"] == VERSION
                     and sum(counts.values()) == baseline["total"]
                     and counts["unmeasured"] == baseline["total"] - certificate["paths"],
                     "baseline counts must partition the release")
    for name, row in certificate["selections"].items():
        evidence.require(len(row) == 1 + len(OUTCOMES) and row[0] == sum(row[1:]),
                         f"baseline row for {name} must sum to its paths")
    # Rows count distinct paths: stdlib omits the eight it shares with upstream.
    columns = list(zip(*certificate["selections"].values()))
    evidence.require([sum(column) for column in columns]
                     == [certificate["paths"], *(counts[outcome] for outcome in OUTCOMES)],
                     "baseline rows must sum to the certificate")
    for outcome, groups in certificate["evidence"].items():
        evidence.require(sum(groups.values()) == counts[outcome],
                         f"baseline evidence must partition {outcome}")
    signal = certificate["compile_signal"]
    evidence.require(signal["flagged_harness_error"] + signal["unflagged_harness_error"]
                     == counts["harness_error"] and signal["flagged_harness_error"] <= signal["flagged"],
                     "compile signal calibration must cover every harness error")
    for name, row in baseline["reported"].items():
        evidence.require(row["paths"] == sum(row[key] for key in REPORTED),
                         f"reported row for {name} must sum to its paths")
    return baseline


def pending_manifests(pins, registered):
    """Pinned PHP 8.4.29 manifests under shards/ that the registry does not import.

    Planning only. The census never discovers selections, and a pending
    manifest earns no credit until it is registered and its report imported.
    """
    known = {policy.manifest.resolve() for policy in evidence.SELECTIONS.values()}
    claimed = set().union(*registered.values())
    pending = {}
    for manifest in sorted(SHARDS.glob(f"*/php-{VERSION}.sha256")):
        if manifest.resolve() in known:
            continue
        paths = set()
        for line in manifest.read_text(encoding="utf-8").splitlines():
            digest, path = line.split("  ", 1)
            evidence.require(pins.get(path) == digest and path not in paths | claimed,
                             f"invalid pending pin in {manifest.parent.name}: {path}")
            paths.add(path)
        evidence.require(paths, f"empty pending manifest {manifest.parent.name}")
        claimed |= paths
        pending[manifest.parent.name] = paths
    return pending


def collect(repo):
    pins = inventory.inventory(repo, VERSION)
    registered = {name: set(evidence.reviewed(name, VERSION, pins)) for name in evidence.SELECTIONS}
    pending = pending_manifests(pins, registered)
    claimed = set().union(*registered.values(), *pending.values())
    cases, signals = [], {}
    for path, data in candidates.blobs(repo, pins, sorted(pins)):
        signals[path] = compile_signal(data)
        if path not in claimed:
            cases.append(Case(path, *candidates.classify(path, data), signals[path]))
    return pins, registered, pending, cases, signals


def ratio(part, whole):
    return f"{100 * part / whole:.6f}%"


def fingerprint(registered):
    text = "".join(f"{name} {evidence.SELECTIONS[name].sha256}\n" for name in sorted(registered))
    return hashlib.sha256(text.encode()).hexdigest()


def analyze(total, baseline, registered, pending, cases, signals):
    """Return output lines. Every release path lands in exactly one `path` line."""
    certificate = baseline["certificate"]
    rows = certificate["selections"]
    evidence.require(rows.keys() <= registered.keys(), "baseline selection missing from registry")
    certified = set().union(*(registered[name] for name in rows))
    evidence.require(len(certified) == certificate["paths"], "baseline paths differ from registry")
    uncertified = set().union(*registered.values()) - certified
    reported = {name: row for name, row in baseline["reported"].items()
                if name in pending and row["paths"] == len(pending[name])}
    unreported = sum(len(paths) for name, paths in pending.items() if name not in reported)
    counts = certificate["counts"]
    out = [f"php-{VERSION} {inventory.RELEASES[VERSION][0]} paths {total} baseline "
           f"{certificate['platform']} {certificate['revision']}\n",
           f"registry selections {len(registered)} paths {len(certified | uncertified)} "
           f"certified {len(rows)} sha256 {fingerprint(registered)}\n",
           f"pending manifests {len(pending)} paths {sum(map(len, pending.values()))} "
           f"reported {len(reported)}\n"]

    paths = [("strict-pass", counts["pass"])]
    for outcome in ("expectation_only", "harness_error"):
        paths += [(f"{outcome.replace('_', '-')}:{group}", count)
                  for group, count in certificate["evidence"][outcome].items()]
    paths.append(("registered-uncertified", len(uncertified)))
    reported_total = Counter()
    for row in reported.values():
        reported_total.update({key: row[key] for key in REPORTED})
    paths += [(f"pending:{key.replace('_', '-')}", reported_total[key]) for key in REPORTED]
    paths.append(("pending:unreported", unreported))
    ready = [case for case in cases if case.tier == "ready"]
    review = Counter(environment(case.reasons) for case in cases if case.tier == "review")
    blocked = [case for case in cases if case.tier == "blocked"]
    primaries = Counter(primary(case.reasons) for case in blocked)
    paths.append(("ready", len(ready)))
    paths += [(f"review:{flag}", review[flag]) for flag in (*ENVIRONMENT, "sections")]
    paths += [(f"blocked:{name}", primaries[name]) for name in CATEGORIES]
    evidence.require(sum(count for _, count in paths) == total, "paths must partition the release")
    out += [f"path {name} {count} {ratio(count, total)}\n" for name, count in paths]

    # Under current rules (scoring, driver and SDK unchanged) a compile-time
    # rejection, a driver refusal and a blocked candidate cannot earn strict credit.
    compile_rejections = counts["harness_error"] - certificate["evidence"]["harness_error"]["halt-compiler-payload"]
    excluded = [("compile-diagnostic", compile_rejections + reported_total["compile_diagnostic"]),
                ("unsupported", reported_total["unsupported"]), ("blocked", len(blocked))]
    ceiling = total - sum(count for _, count in excluded)
    open_signal = sum(case.signal for case in cases if case.tier != "blocked")
    calibration = certificate["compile_signal"]
    measured_signal = sum(signals[path] for path in certified)
    estimate = round(open_signal * calibration["flagged_harness_error"] / calibration["flagged"])
    out.append(f"limit strict-now {counts['pass']} {ratio(counts['pass'], total)}\n")
    out += [f"limit excluded-{name} {count}\n" for name, count in excluded]
    out.append(f"limit ceiling-current-rules {ceiling} {ratio(ceiling, total)}\n")
    out.append(f"limit compile-signal certified {measured_signal} baseline {calibration['flagged']} "
               f"rejections {calibration['flagged_harness_error']} missed "
               f"{calibration['unflagged_harness_error']}\n")
    out.append(f"limit compile-signal-open {open_signal} expected-rejections {estimate}\n")
    out.append(f"limit ceiling-estimated {ceiling - estimate} {ratio(ceiling - estimate, total)}\n")

    running = 0
    for name in CATEGORIES:
        running += primaries[name]
        sole = sum(all(category(reason) == name for reason in case.reasons) for case in blocked)
        out.append(f"unlock category {name} primary {primaries[name]} sole {sole} "
                   f"cumulative {running}\n")
    sole = Counter(case.reasons[0] for case in blocked if len(case.reasons) == 1)
    for reason, count in sorted(sole.items(), key=lambda item: (-item[1], item[0])):
        out.append(f"unlock reason {reason} {category(reason)} sole {count}\n")

    scoped, pinned = defaultdict(Counter), Counter()
    for case in cases:
        scoped[candidates.scope_of(case.path)][case.tier] += 1
    for paths_ in pending.values():
        pinned.update(candidates.scope_of(path) for path in paths_)
    for scope in candidates.SCOPES:
        tiers = scoped[scope.name]
        open_ = tiers["ready"] + tiers["review"]
        capacity = max(0, BATCH - pinned[scope.name])
        out.append(f"scope {scope.name} pinned {pinned[scope.name]} ready {tiers['ready']} "
                   f"review {tiers['review']} blocked {tiers['blocked']} "
                   f"residual {max(0, open_ - capacity)}\n")

    groups = defaultdict(Counter)
    for case in cases:
        if case.tier != "blocked" and candidates.scope_of(case.path) == "unscoped":
            groups[group(case.path)][case.tier] += 1
            groups[group(case.path)]["signal"] += case.signal
            if case.tier == "review":
                groups[group(case.path)][environment(case.reasons)] += 1
    for name, tiers in sorted(groups.items(), key=lambda item: (-item[1]["ready"] - item[1]["review"],
                                                               item[0])):
        flags = " ".join(f"{flag} {tiers[flag]}" for flag in (*ENVIRONMENT, "sections") if tiers[flag])
        out.append(f"unscoped {name} ready {tiers['ready']} review {tiers['review']} "
                   f"signal {tiers['signal']} {flags}".rstrip() + "\n")

    suites = defaultdict(Counter)
    for path in certified | uncertified:
        suites[candidates.suite(path)]["certified" if path in certified else "uncertified"] += 1
    for paths_ in pending.values():
        for path in paths_:
            suites[candidates.suite(path)]["pending"] += 1
    for case in cases:
        suites[candidates.suite(case.path)][case.tier] += 1
    for name, tiers in sorted(suites.items()):
        values = " ".join(f"{key} {tiers[key]}" for key in
                          ("certified", "uncertified", "pending", "ready", "review", "blocked"))
        out.append(f"suite {name} paths {sum(tiers.values())} {values}\n")
    return out


def group(path):
    """Directory used to propose follow-up scopes for unscoped candidates."""
    parts = path.split("/")
    if parts[:3] == ["ext", "standard", "tests"]:
        return "/".join(parts[:4 if len(parts) > 4 else 3]) + "/"
    return candidates.suite(path) + "/"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="trusted local php-src repository with the tag")
    args = parser.parse_args()
    try:
        baseline = load_baseline()
        pins, registered, pending, cases, signals = collect(args.repo)
        lines = analyze(len(pins), baseline, registered, pending, cases, signals)
        sys.stdout.write("".join(lines))
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

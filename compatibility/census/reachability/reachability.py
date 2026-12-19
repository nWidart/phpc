"""Assign every PHP 8.4.29 PHPT one verification path without running any test.

Reads pinned Git blobs, the census registry, pinned shard manifests and
sanitized baseline counts. Never checks out files, invokes PHP, runs a PHPT
section or changes a score. The output is a plan: only imported reports
change the census. `bound` lines follow from certified evidence and the
census rules. `reported` lines also trust local results that await
registration. `scenario` and `static-unlock` lines depend on static tiers and
heuristics, which can be wrong in either direction.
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


class Manifest(NamedTuple):
    sha256: str  # of the whole manifest file
    paths: frozenset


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


SHA256 = re.compile(r"[0-9a-f]{64}")


def load_baseline(path=BASELINE):
    baseline = json.loads(path.read_bytes(), object_pairs_hook=evidence.unique)
    certificate = baseline["certificate"]
    counts = certificate["counts"]
    rows = certificate["selections"]
    evidence.require(baseline["version"] == VERSION
                     and sum(counts.values()) == baseline["total"]
                     and counts["unmeasured"] == baseline["total"] - certificate["paths"],
                     "baseline counts must partition the release")
    for name, row in rows.items():
        evidence.require(SHA256.fullmatch(row["sha256"])
                         and row["paths"] == sum(row[key] for key in OUTCOMES),
                         f"baseline row for {name} must name its manifest and sum to its paths")
    # Rows count distinct paths: stdlib omits the eight it shares with upstream.
    for key, total in (("paths", certificate["paths"]),
                       *((outcome, counts[outcome]) for outcome in OUTCOMES)):
        evidence.require(sum(row[key] for row in rows.values()) == total,
                         f"baseline rows must sum to the certificate {key}")
    for outcome, groups in certificate["evidence"].items():
        evidence.require(sum(groups.values()) == counts[outcome],
                         f"baseline evidence must partition {outcome}")
    signal = certificate["compile_signal"]
    evidence.require(signal["flagged_harness_error"] + signal["unflagged_harness_error"]
                     == counts["harness_error"] and signal["flagged_harness_error"] <= signal["flagged"],
                     "compile signal calibration must cover every harness error")
    for name, row in baseline["reported"].items():
        evidence.require(SHA256.fullmatch(row["sha256"])
                         and row["paths"] == sum(row[key] for key in REPORTED),
                         f"reported row for {name} must name its manifest and sum to its paths")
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
        raw = manifest.read_bytes()
        paths = set()
        for line in raw.decode("utf-8").splitlines():
            digest, path = line.split("  ", 1)
            evidence.require(pins.get(path) == digest and path not in paths | claimed,
                             f"invalid pending pin in {manifest.parent.name}: {path}")
            paths.add(path)
        evidence.require(paths, f"empty pending manifest {manifest.parent.name}")
        claimed |= paths
        pending[manifest.parent.name] = Manifest(hashlib.sha256(raw).hexdigest(), frozenset(paths))
    return pending


def collect(repo):
    pins = inventory.inventory(repo, VERSION)
    registered = {name: set(evidence.reviewed(name, VERSION, pins)) for name in evidence.SELECTIONS}
    pending = pending_manifests(pins, registered)
    claimed = set().union(*registered.values(), *(manifest.paths for manifest in pending.values()))
    cases, signals = [], {}
    for path, data in candidates.blobs(repo, pins, sorted(pins)):
        signals[path] = compile_signal(data)
        if path not in claimed:
            cases.append(Case(path, *candidates.classify(path, data), signals[path]))
    return pins, registered, pending, cases, signals


def ratio(part, whole):
    return f"{100 * part / whole:.6f}%"


def inputs(baseline, registered, pending, reported):
    """Lines that identify every input besides php-src and the analysis code."""
    canonical = json.dumps(baseline, sort_keys=True, separators=(",", ":")).encode()
    registry = "".join(f"{name} {evidence.SELECTIONS[name].sha256}\n" for name in sorted(registered))
    lines = [f"input baseline sha256 {hashlib.sha256(canonical).hexdigest()}\n",
             f"input registry selections {len(registered)} "
             f"sha256 {hashlib.sha256(registry.encode()).hexdigest()}\n"]
    lines += [f"input pending {name} paths {len(manifest.paths)} sha256 {manifest.sha256} "
              f"reported {'yes' if name in reported else 'no'}\n"
              for name, manifest in sorted(pending.items())]
    lines.append(f"input all sha256 {hashlib.sha256(''.join(lines).encode()).hexdigest()}\n")
    return lines


def estimate(flagged, calibration):
    return round(flagged * calibration["flagged_harness_error"] / calibration["flagged"])


def analyze(total, baseline, registered, pending, cases, signals):
    """Return output lines. Every release path lands in exactly one `path` line."""
    certificate = baseline["certificate"]
    rows = certificate["selections"]
    for name, row in rows.items():
        # Bind each certified count to the exact manifest, not just its size.
        evidence.require(name in registered and evidence.SELECTIONS[name].sha256 == row["sha256"],
                         f"certified manifest for {name} is missing or changed")
    certified = set().union(*(registered[name] for name in rows))
    evidence.require(len(certified) == certificate["paths"], "baseline paths differ from registry")
    uncertified = set().union(*registered.values()) - certified
    # A reported result applies only to the byte-identical manifest it measured.
    reported = {name: row for name, row in baseline["reported"].items()
                if name in pending and pending[name].sha256 == row["sha256"]}
    unreported = sum(len(manifest.paths) for name, manifest in pending.items() if name not in reported)
    counts = certificate["counts"]
    out = [f"php-{VERSION} {inventory.RELEASES[VERSION][0]} paths {total}\n",
           f"certificate {certificate['platform']} {certificate['revision']} registry "
           f"{certificate['registry']} selections {len(rows)} paths {len(certified)}\n",
           *inputs(baseline, registered, pending, reported)]

    paths = [("strict-pass", counts["pass"])]
    for outcome in ("expectation_only", "harness_error"):
        paths += [(f"certified-{outcome.replace('_', '-')}:{group}", count)
                  for group, count in certificate["evidence"][outcome].items()]
    paths.append(("registered-uncertified", len(uncertified)))
    reported_total = Counter()
    for row in reported.values():
        reported_total.update({key: row[key] for key in REPORTED})
    paths += [(f"pending:{key.replace('_', '-')}", reported_total[key]) for key in REPORTED]
    paths.append(("pending:unreported", unreported))
    review = Counter(environment(case.reasons) for case in cases if case.tier == "review")
    blocked = [case for case in cases if case.tier == "blocked"]
    primaries = Counter(primary(case.reasons) for case in blocked)
    paths.append(("static-ready", sum(case.tier == "ready" for case in cases)))
    paths += [(f"static-review:{flag}", review[flag]) for flag in (*ENVIRONMENT, "sections")]
    paths += [(f"static-blocked:{name}", primaries[name]) for name in CATEGORIES]
    evidence.require(sum(count for _, count in paths) == total, "paths must partition the release")
    out += [f"path {name} {count} {ratio(count, total)}\n" for name, count in paths]

    # Census scoring never credits a compile-time rejection: no VM program runs.
    rejections = counts["harness_error"] - certificate["evidence"]["harness_error"]["halt-compiler-payload"]
    bound = total - rejections
    out += [f"bound strict-now {counts['pass']} {ratio(counts['pass'], total)}\n",
            f"bound certified-compile-rejections {rejections}\n",
            f"bound strict-max {bound} {ratio(bound, total)}\n"]
    local = bound - reported_total["compile_diagnostic"] - reported_total["unsupported"]
    out += [f"reported compile-rejections {reported_total['compile_diagnostic']}\n",
            f"reported driver-refusals {reported_total['unsupported']}\n",
            f"reported strict-max {local} {ratio(local, total)}\n"]

    calibration = certificate["compile_signal"]
    platform = [case for case in blocked if primary(case.reasons) == "platform"]
    open_flags = sum(case.signal for case in cases if case.tier != "blocked")
    all_flags = sum(case.signal for case in cases)
    other_flags = sum(case.signal for case in cases if case not in platform)
    scenarios = [
        ("static-blocked-stay", local - len(blocked)),
        ("static-blocked-stay-and-signal", local - len(blocked) - estimate(open_flags, calibration)),
        ("signal", local - estimate(all_flags, calibration)),
        ("signal-without-platform", local - estimate(other_flags, calibration) - len(platform)),
    ]
    out.append(f"scenario compile-signal certified {sum(signals[path] for path in certified)} "
               f"baseline {calibration['flagged']} rejections {calibration['flagged_harness_error']} "
               f"missed {calibration['unflagged_harness_error']}\n")
    out.append(f"scenario compile-signal-unmeasured {all_flags} static-open {open_flags} "
               f"expected-rejections {estimate(all_flags, calibration)} "
               f"static-open-expected {estimate(open_flags, calibration)}\n")
    out += [f"scenario strict-max-if-{name} {count} {ratio(count, total)}\n" for name, count in scenarios]

    running = 0
    for name in CATEGORIES:
        running += primaries[name]
        sole = sum(all(category(reason) == name for reason in case.reasons) for case in blocked)
        out.append(f"static-unlock category {name} primary {primaries[name]} sole {sole} "
                   f"cumulative {running}\n")
    sole = Counter(case.reasons[0] for case in blocked if len(case.reasons) == 1)
    for reason, count in sorted(sole.items(), key=lambda item: (-item[1], item[0])):
        out.append(f"static-unlock reason {reason} {category(reason)} sole {count}\n")

    scoped, pinned = defaultdict(Counter), Counter()
    for case in cases:
        scoped[candidates.scope_of(case.path)][case.tier] += 1
    for path in set(uncertified).union(*(manifest.paths for manifest in pending.values())):
        pinned[candidates.scope_of(path)] += 1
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
    for manifest in pending.values():
        for path in manifest.paths:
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

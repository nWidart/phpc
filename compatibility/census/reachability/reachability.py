"""Assign every PHP 8.4.29 PHPT one verification path without running any test.

Reads pinned Git blobs, the census registry, pinned shard manifests and
sanitized baseline counts. Never checks out files, invokes PHP, runs a PHPT
section or changes a score. The output is a plan: only imported reports
change the census. `bound` lines follow from certified evidence and the
census rules. `reported` lines also trust local results that await
registration. `calibration` lines are measured: how certified paths of each
static class fared. `scenario`, `static-unlock`, `batch` and `plan` lines
depend on static tiers and heuristics, which can be wrong in either
direction. Their estimates apply certified pass rates to unreviewed
candidates and are never evidence.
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
import scopes  # noqa: E402

VERSION = "8.4.29"
BASELINE = HERE / "baseline.json"
SHARDS = COMPAT / "shards"
BATCH = 160  # most cases one assigned scope review may pin
TARGET = 10860  # 50% of the release: the next strict coverage milestone
# Every certified outcome except a pass is partitioned by its reviewed evidence.
OUTCOMES = evidence.OUTCOMES
REPORTED = ("pass", "expectation_only", "compile_diagnostic", "unsupported")
# Evidence groups whose stock PHP run is a compile-time rejection. Census
# scoring never credits them: no VM program can run.
REJECTION_GROUPS = ("compile-rejection", "compile-refusal", "matching-rejection")
# Outcomes the census rules never credit as strict passes, whatever the build.
NO_CREDIT = ("xfail", "diagnostic_only")
# Review flags that need a driver or environment change before a batch can
# rely on them. Proposed batches take only ready and other review candidates.
DEFERRED = ("network", "process", "stdio", "filesystem")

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
REVISION = re.compile(r"[0-9a-f]{40}")


def registry_digest(manifests):
    """Fingerprint of selection names and manifest hashes, as `input registry` prints it."""
    text = "".join(f"{name} {digest}\n" for name, digest in sorted(manifests.items()))
    return hashlib.sha256(text.encode()).hexdigest()


def calibration_key(case):
    """Static class used to compare certified outcomes with unmeasured candidates."""
    key = case.tier if case.tier != "review" else f"review:{environment(case.reasons)}"
    return key + (":signal" if case.signal else "")


def load_baseline(path=BASELINE):
    baseline = json.loads(path.read_bytes(), object_pairs_hook=evidence.unique)
    certificate = baseline["certificate"]
    counts = certificate["counts"]
    rows = certificate["selections"]
    evidence.require(baseline["version"] == VERSION
                     and counts.keys() == {*OUTCOMES, "unmeasured"}
                     and sum(counts.values()) == baseline["total"]
                     and counts["unmeasured"] == baseline["total"] - certificate["paths"],
                     "baseline counts must partition the release")
    evidence.require(REVISION.fullmatch(certificate["revision"])
                     and SHA256.fullmatch(certificate["registry"])
                     and certificate["registry"] == registry_digest(
                         {name: row["sha256"] for name, row in rows.items()}),
                     "baseline must name its revision and the registry it certified")
    for name, row in rows.items():
        outcomes = row.keys() - {"sha256", "paths"}
        evidence.require(SHA256.fullmatch(row["sha256"]) and outcomes <= set(OUTCOMES)
                         and all(row[key] > 0 for key in outcomes)
                         and row["paths"] == sum(row[key] for key in outcomes),
                         f"baseline row for {name} must name its manifest and sum to its paths")
    # Rows count distinct paths: stdlib omits the eight it shares with upstream.
    for key, total in (("paths", certificate["paths"]),
                       *((outcome, counts[outcome]) for outcome in OUTCOMES)):
        evidence.require(sum(row.get(key, 0) for row in rows.values()) == total,
                         f"baseline rows must sum to the certificate {key}")
    groups = certificate["evidence"]
    evidence.require(groups.keys() == {key for key in OUTCOMES if key != "pass" and counts[key]},
                     "baseline evidence must cover every non-passing outcome")
    for outcome, group in groups.items():
        evidence.require(sum(group.values()) == counts[outcome] and all(group.values()),
                         f"baseline evidence must partition {outcome}")
    signal = certificate["compile_signal"]
    rejections = sum(group.get(name, 0) for group in groups.values() for name in REJECTION_GROUPS)
    evidence.require(signal["flagged_rejection"] + signal["unflagged_rejection"] == rejections
                     and signal["flagged_rejection"] <= signal["flagged"],
                     "compile signal calibration must cover every compile rejection")
    calibration = certificate["calibration"]
    evidence.require(sum(row["paths"] for row in calibration.values()) == certificate["paths"]
                     and sum(row["pass"] for row in calibration.values()) == counts["pass"]
                     and all(0 <= row["pass"] <= row["paths"] for row in calibration.values()),
                     "calibration must partition the certified paths and passes")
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
    """Return the pins, the registry, pending manifests and a static Case for every path."""
    pins = inventory.inventory(repo, VERSION)
    registered = {name: set(evidence.reviewed(name, VERSION, pins)) for name in evidence.SELECTIONS}
    pending = pending_manifests(pins, registered)
    static = {path: Case(path, *candidates.classify(path, data), compile_signal(data))
              for path, data in candidates.blobs(repo, pins, sorted(pins))}
    return pins, registered, pending, static


def ratio(part, whole):
    return f"{100 * part / whole:.6f}%"


def inputs(baseline, registered, pending, reported):
    """Lines that identify every input besides php-src and the analysis code."""
    canonical = json.dumps(baseline, sort_keys=True, separators=(",", ":")).encode()
    registry = registry_digest({name: evidence.SELECTIONS[name].sha256 for name in registered})
    lines = [f"input baseline sha256 {hashlib.sha256(canonical).hexdigest()}\n",
             f"input registry selections {len(registered)} sha256 {registry}\n"]
    lines += [f"input pending {name} paths {len(manifest.paths)} sha256 {manifest.sha256} "
              f"reported {'yes' if name in reported else 'no'}\n"
              for name, manifest in sorted(pending.items())]
    lines.append(f"input all sha256 {hashlib.sha256(''.join(lines).encode()).hexdigest()}\n")
    return lines


def estimate(flagged, calibration):
    return round(flagged * calibration["flagged_rejection"] / calibration["flagged"])


def tier_rates(calibration):
    """Certified pass counts pooled by tier and signal: (passes, paths) per pooled key."""
    pooled = defaultdict(lambda: [0, 0])
    for key, row in calibration.items():
        tier, signal = key.split(":")[0], key.endswith(":signal")
        pooled[tier, signal][0] += row["pass"]
        pooled[tier, signal][1] += row["paths"]
    return pooled


def expected(cases, pooled):
    """Strict passes the cases would give at the certified pass rate of their tier."""
    total = 0
    for case in cases:
        passes, paths = pooled.get((case.tier, case.signal), (0, 0))
        total += passes / paths if paths else 0
    return int(total)


def eligible(case):
    """A candidate a further scope batch could take without driver or environment work."""
    return not case.signal and (case.tier == "ready" or case.tier == "review"
                                and environment(case.reasons) not in DEFERRED)


ORDER = ("ready", "sections", "memory", "random", "clock", "include")


def batch_order(case):
    return ORDER.index("ready" if case.tier == "ready" else environment(case.reasons)), case.path


def batches(cases, registered):
    """Disjoint proposals of at most BATCH eligible candidates per scope, in scope order.

    Each scope's pool is disjoint from every other, so the proposals are too.
    A name is only a suggestion: scopes.owner() must map it before the census
    can register it.
    """
    owned = Counter(scopes.owner(name) for name in registered)
    pools = defaultdict(list)
    for case in sorted(filter(eligible, cases), key=batch_order):
        pools[candidates.scope_of(case.path)].append(case)
    proposals = []
    for scope in candidates.SCOPES:
        pool, number = pools[scope.name], owned[scope.name]
        for start in range(0, len(pool), BATCH):
            number += 1
            name = scope.name if number == 1 else f"{scope.name}-{number}"
            proposals.append((name, scope.name, pool[start:start + BATCH]))
    return proposals


def analyze(total, baseline, registered, pending, static):
    """Return output lines. Every release path lands in exactly one `path` line."""
    certificate = baseline["certificate"]
    rows = certificate["selections"]
    for name, row in rows.items():
        # Bind each certified count to the exact manifest, not just its size.
        evidence.require(name in registered and evidence.SELECTIONS[name].sha256 == row["sha256"],
                         f"certified manifest for {name} is missing or changed")
    certified = set().union(*(registered[name] for name in rows))
    evidence.require(len(certified) == certificate["paths"], "baseline paths differ from registry")
    calibration = certificate["calibration"]
    classes = Counter(calibration_key(static[path]) for path in certified)
    evidence.require(classes == {key: row["paths"] for key, row in calibration.items()},
                     "baseline calibration differs from the static classes of certified paths")
    uncertified = set().union(*registered.values()) - certified
    claimed = certified | uncertified | set().union(*(m.paths for m in pending.values()))
    cases = [case for path, case in sorted(static.items()) if path not in claimed]
    # A reported result applies only to the byte-identical manifest it measured.
    reported = {name: row for name, row in baseline["reported"].items()
                if name in pending and pending[name].sha256 == row["sha256"]}
    unreported = sum(len(manifest.paths) for name, manifest in pending.items() if name not in reported)
    counts = certificate["counts"]
    groups = certificate["evidence"]
    out = [f"php-{VERSION} {inventory.RELEASES[VERSION][0]} paths {total}\n",
           f"certificate {certificate['platform']} {certificate['revision']} registry "
           f"{certificate['registry']} selections {len(rows)} paths {len(certified)}\n",
           *inputs(baseline, registered, pending, reported)]

    paths = [("strict-pass", counts["pass"])]
    for outcome in OUTCOMES[1:]:
        paths += [(f"certified-{outcome.replace('_', '-')}:{group}", count)
                  for group, count in groups.get(outcome, {}).items()]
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
    # It never credits an upstream XFAIL or an unseeded diagnostic either.
    rejections = sum(group.get(name, 0) for group in groups.values() for name in REJECTION_GROUPS)
    no_credit = sum(counts[outcome] for outcome in NO_CREDIT)
    bound = total - rejections - no_credit
    out += [f"bound strict-now {counts['pass']} {ratio(counts['pass'], total)}\n",
            f"bound certified-compile-rejections {rejections}\n",
            f"bound certified-no-credit {no_credit}\n",
            f"bound strict-max {bound} {ratio(bound, total)}\n"]
    local = bound - reported_total["compile_diagnostic"] - reported_total["unsupported"]
    out += [f"reported compile-rejections {reported_total['compile_diagnostic']}\n",
            f"reported driver-refusals {reported_total['unsupported']}\n",
            f"reported strict-max {local} {ratio(local, total)}\n"]

    signal = certificate["compile_signal"]
    platform = [case for case in blocked if primary(case.reasons) == "platform"]
    open_flags = sum(case.signal for case in cases if case.tier != "blocked")
    all_flags = sum(case.signal for case in cases)
    other_flags = sum(case.signal for case in cases if case not in platform)
    scenarios = [
        ("static-blocked-stay", local - len(blocked)),
        ("static-blocked-stay-and-signal", local - len(blocked) - estimate(open_flags, signal)),
        ("signal", local - estimate(all_flags, signal)),
        ("signal-without-platform", local - estimate(other_flags, signal) - len(platform)),
    ]
    out.append(f"scenario compile-signal certified {sum(static[path].signal for path in certified)} "
               f"baseline {signal['flagged']} rejections {signal['flagged_rejection']} "
               f"missed {signal['unflagged_rejection']}\n")
    out.append(f"scenario compile-signal-unmeasured {all_flags} static-open {open_flags} "
               f"expected-rejections {estimate(all_flags, signal)} "
               f"static-open-expected {estimate(open_flags, signal)}\n")
    out += [f"scenario strict-max-if-{name} {count} {ratio(count, total)}\n" for name, count in scenarios]

    # Measured: how certified paths of each static class fared. Reviewed
    # selections took the easiest candidates first, so the rates flatter
    # what remains.
    for key, row in sorted(calibration.items()):
        out.append(f"calibration {key} certified {row['paths']} pass {row['pass']} "
                   f"{ratio(row['pass'], row['paths'])}\n")

    running = 0
    for name in CATEGORIES:
        running += primaries[name]
        sole = sum(all(category(reason) == name for reason in case.reasons) for case in blocked)
        out.append(f"static-unlock category {name} primary {primaries[name]} sole {sole} "
                   f"cumulative {running}\n")
    sole = Counter(case.reasons[0] for case in blocked if len(case.reasons) == 1)
    for reason, count in sorted(sole.items(), key=lambda item: (-item[1], item[0])):
        out.append(f"static-unlock reason {reason} {category(reason)} sole {count}\n")

    pooled = tier_rates(calibration)
    scoped, measured = defaultdict(Counter), Counter()
    for case in cases:
        scope = candidates.scope_of(case.path)
        scoped[scope][case.tier] += 1
        scoped[scope]["signal"] += case.signal and case.tier != "blocked"
        scoped[scope]["eligible"] += eligible(case)
    for path in claimed:
        measured[candidates.scope_of(path)] += 1
    for scope in candidates.SCOPES:
        tiers = scoped[scope.name]
        out.append(f"scope {scope.name} measured {measured[scope.name]} ready {tiers['ready']} "
                   f"review {tiers['review']} blocked {tiers['blocked']} signal {tiers['signal']} "
                   f"eligible {tiers['eligible']}\n")

    directories = defaultdict(Counter)
    eligible_unscoped = defaultdict(list)
    for case in cases:
        if case.tier != "blocked" and candidates.scope_of(case.path) == "unscoped":
            name = group(case.path)
            directories[name][case.tier] += 1
            directories[name]["signal"] += case.signal
            if case.tier == "review":
                directories[name][environment(case.reasons)] += 1
            if eligible(case):
                eligible_unscoped[name].append(case)
    for name, tiers in sorted(directories.items(), key=lambda item: (-item[1]["ready"] - item[1]["review"],
                                                                 item[0])):
        flags = " ".join(f"{flag} {tiers[flag]}" for flag in (*ENVIRONMENT, "sections") if tiers[flag])
        out.append(f"unscoped {name} ready {tiers['ready']} review {tiers['review']} "
                   f"signal {tiers['signal']} {flags} eligible {len(eligible_unscoped[name])} "
                   f"estimate {expected(eligible_unscoped[name], pooled)}\n")

    # Static estimates, not measurements. Each batch still needs a full review.
    needed = max(0, TARGET - counts["pass"])
    out.append(f"plan target {TARGET} {ratio(TARGET, total)} strict-now {counts['pass']} needs {needed}\n")
    # Measured paths that a compiler, driver or SDK change could turn into passes.
    fixable = {outcome: counts[outcome] - sum(groups.get(outcome, {}).get(name, 0)
                                              for name in REJECTION_GROUPS)
               for outcome in OUTCOMES if outcome != "pass" and outcome not in NO_CREDIT}
    out.append(f"plan certified-fixable {sum(fixable.values())} "
               + " ".join(f"{key.replace('_', '-')} {value}" for key, value in fixable.items() if value)
               + "\n")
    proposals = batches(cases, registered)
    proposed = set()
    running = 0
    for name, scope, members in proposals:
        chosen = {case.path for case in members}
        evidence.require(not chosen & proposed, f"overlapping proposal {name}")
        proposed |= chosen
        tiers = Counter(case.tier for case in members)
        gain = expected(members, pooled)
        running += gain
        digest = hashlib.sha256("".join(f"{path}\n" for path in sorted(chosen)).encode()).hexdigest()
        out.append(f"batch {name} scope {scope} paths {len(members)} ready {tiers['ready']} "
                   f"review {tiers['review']} owner {'yes' if scopes.owner(name) == scope else 'no'} "
                   f"estimate {gain} cumulative {running} sha256 {digest}\n")
    unscoped_gain = sum(expected(members, pooled) for members in eligible_unscoped.values())
    out.append(f"plan scope-batches {len(proposals)} paths {len(proposed)} estimate {running}\n")
    out.append(f"plan unscoped-eligible paths {sum(map(len, eligible_unscoped.values()))} "
               f"estimate {unscoped_gain}\n")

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


def proposal(name, cases, registered):
    """The sorted paths of one proposed batch, for review."""
    for batch, _, members in batches(cases, registered):
        if batch == name:
            return sorted(case.path for case in members)
    raise ValueError(f"no proposed batch {name}")


def group(path):
    """Directory used to propose follow-up scopes for unscoped candidates."""
    parts = path.split("/")
    if parts[:3] == ["ext", "standard", "tests"]:
        return "/".join(parts[:4 if len(parts) > 4 else 3]) + "/"
    return candidates.suite(path) + "/"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="trusted local php-src repository with the tag")
    parser.add_argument("--batch", metavar="NAME", help="list the paths of one proposed batch")
    args = parser.parse_args()
    try:
        baseline = load_baseline()
        pins, registered, pending, static = collect(args.repo)
        lines = analyze(len(pins), baseline, registered, pending, static)
        if args.batch:
            claimed = set().union(*registered.values(), *(m.paths for m in pending.values()))
            cases = [case for path, case in sorted(static.items()) if path not in claimed]
            lines = [f"{path}\n" for path in proposal(args.batch, cases, registered)]
        sys.stdout.write("".join(lines))
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

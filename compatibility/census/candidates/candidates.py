"""Group unmeasured PHP 8.4.29 PHPTs into disjoint review scopes without running them.

Reads pinned Git blobs only. Never checks out files, invokes PHP or runs a
PHPT section. A candidate is unreviewed: membership grants no permission
to execute it and is never evidence of agreement.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import io
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(1, str(HERE.parent.parent))
import evidence  # noqa: E402
import inventory  # noqa: E402
import phpt  # noqa: E402
from scopes import SCOPES, SECOND_BATCHES, batch, scope_of  # noqa: E402,F401

VERSION = "8.4.29"

# Modules in the full SDK profile: PHP's always-enabled extensions plus the
# configure flags in experiments/embedded/configure.sh. Tests for any other
# extension need a different runtime.
SDK_EXTENSIONS = frozenset("""
    core date hash json pcre random reflection spl standard
    opcache tokenizer ctype filter session pdo posix pcntl bcmath mbstring openssl zlib
    libxml dom fileinfo iconv xml simplexml xmlreader xmlwriter sqlite3 pdo_sqlite phar
    exif sockets shmop
""".split())

# Static text patterns that need a human decision before execution. They
# flag possible environment dependence. They never prove that a test is safe.
HAZARDS = {
    "filesystem": r"\b(?:fopen|file_put_contents|file_get_contents|unlink|mkdir|rmdir|tempnam"
                  r"|tmpfile|touch|chmod|chown|opendir|scandir|glob|rename|copy|readfile|file"
                  r"|is_file|is_dir|file_exists|realpath|symlink|link|stat|lstat|fstat"
                  r"|disk_free_space|ftruncate|flock)\s*\(|__DIR__|__FILE__",
    "include": r"\b(?:include|require)(?:_once)?\b",
    "process": r"\b(?:proc_open|shell_exec|exec|system|passthru|popen|pcntl_\w+|posix_\w+"
               r"|getmypid|putenv|getenv)\s*\(|PHP_BINARY|TEST_PHP_\w+|`",
    "network": r"\b(?:fsockopen|pfsockopen|stream_socket_\w+|socket_\w+|curl_\w+|gethostby\w+"
               r"|dns_\w+|mail|ftp_\w+)\s*\(|\b(?:https?|ftp|tcp|udp|ssl|tls)://",
    "clock": r"\b(?:time|microtime|hrtime|sleep|usleep|time_nanosleep|set_time_limit"
             r"|getrusage|gettimeofday)\s*\(",
    "random": r"\b(?:rand|mt_rand|random_int|random_bytes|uniqid|shuffle|str_shuffle|array_rand"
              r"|lcg_value)\s*\(|\bRandom\\",
    "memory": r"\b(?:memory_get_usage|memory_get_peak_usage|memory_reset_peak_usage|gc_status"
              r"|gc_mem_caches)\s*\(|\bmemory_limit\b",
    "stdio": r"\bSTD(?:IN|OUT|ERR)\b|php://(?:stdin|stdout|stderr|fd|output|input)",
}
HAZARD_PATTERNS = {name: re.compile(pattern.encode(), re.I) for name, pattern in HAZARDS.items()}
# Sections that make a run depend on more than FILE and one expectation.
REVIEW_SECTIONS = ("SKIPIF", "CLEAN", "INI", "ARGS", "STDIN", "ENV", "XFAIL", "FLAKY",
                   "FILE_EXTERNAL", "EXPECTREGEX")
SKIPIF_EXTENSION = re.compile(rb"""extension_loaded\(\s*['"]([A-Za-z0-9_]+)['"]""")


class Candidate(NamedTuple):
    path: str
    sha256: str
    tier: str  # ready, review or blocked
    reasons: tuple


def suite(path):
    parts = path.split("/")
    return "/".join(parts[:2]) if parts[0] in ("ext", "sapi") else parts[0]


def measured(pins):
    """Every path claimed by a registered selection, checked against its frozen hash."""
    return {path for name in evidence.SELECTIONS
            for path in evidence.reviewed(name, VERSION, pins)}


def blobs(repo, pins, paths):
    """Yield each path with its pinned bytes, read by tree path from the frozen commit."""
    commit = inventory.RELEASES[VERSION][0]
    request = b"".join(f"{commit}:{path}\n".encode() for path in paths)
    stream = io.BytesIO(inventory.git(repo, "cat-file", "--batch", data=request))
    for path in paths:
        _, kind, size = stream.readline().split()
        blob = stream.read(int(size))
        if kind != b"blob" or stream.read(1) != b"\n" or hashlib.sha256(blob).hexdigest() != pins[path]:
            raise ValueError(f"blob differs from pin for {path}")
        yield path, blob
    if stream.read():
        raise ValueError("extra Git batch output")


def reason(exc):
    return re.sub(r"[^A-Za-z0-9_.:+=-]+", "_", str(exc)).strip("_")


def classify(path, data):
    """Return the tier and sorted reasons for one PHPT from its bytes alone."""
    blocked, review = set(), set()
    owner = suite(path)
    if owner.startswith("ext/") and owner[4:] not in SDK_EXTENSIONS:
        blocked.add(f"extension:{owner[4:]}")
    if owner.startswith("sapi/") and owner != "sapi/cli":
        blocked.add(f"sapi:{owner[5:]}")
    names = {m[1].decode() for m in phpt.HEADER.finditer(data)}
    unknown = names - phpt.SUPPORTED
    blocked.update(f"unsupported-section:{name}" for name in unknown)
    try:
        sections = phpt.parse(data)
    except phpt.Unsupported as exc:
        if not unknown and "FILE_EXTERNAL" not in str(exc):
            blocked.add("driver:" + reason(exc))
        sections = {}
        for i, header in enumerate(headers := list(phpt.HEADER.finditer(data))):
            end = headers[i + 1].start() if i + 1 < len(headers) else len(data)
            sections.setdefault(header[1].decode(), data[header.end() + 1:end])
    needed = {line.strip().lower().decode(errors="replace")
              for line in sections.get("EXTENSIONS", b"").splitlines() if line.strip()}
    needed |= {m[1].decode().lower() for m in SKIPIF_EXTENSION.finditer(sections.get("SKIPIF", b""))}
    blocked.update(f"extension:{name}" for name in needed - SDK_EXTENSIONS)
    for key, check in (("INI", lambda d: phpt.ini_flags(d, Path("/"), zend_test="zend_test" in needed)),
                       ("ENV", phpt.case_environment)):
        try:
            check(sections.get(key, b""))
        except phpt.Unsupported as exc:
            blocked.add(f"{key.lower()}:" + reason(exc))
    review.update("section:" + name for name in REVIEW_SECTIONS if name in names)
    code = b"\n".join(sections.get(name, b"") for name in ("FILE", "FILEEOF", "SKIPIF", "CLEAN", "INI"))
    review.update(name for name, pattern in HAZARD_PATTERNS.items() if pattern.search(code))
    if blocked:
        return "blocked", tuple(sorted(blocked))
    return ("review" if review else "ready"), tuple(sorted(review))


def collect(repo):
    pins = inventory.inventory(repo, VERSION)
    claimed = measured(pins)
    paths = sorted(set(pins) - claimed)
    return pins, claimed, [Candidate(path, pins[path], *classify(path, data))
                           for path, data in blobs(repo, pins, paths)]


def rows(candidates):
    return "".join(f"{c.sha256}  {c.path}  {c.tier}  {','.join(c.reasons) or '-'}\n"
                   for c in candidates).encode()


def summary(pins, claimed, candidates):
    """Deterministic text that freezes every denominator, scope and grouping."""
    commit, total = inventory.RELEASES[VERSION]
    if len(pins) != total or len(claimed) + len(candidates) != total:
        raise ValueError("candidates and measured paths must partition the release")
    lines = [f"php-{VERSION} {commit} paths {total} measured {len(claimed)} "
             f"candidates {len(candidates)}\n"]
    scoped = defaultdict(list)
    for candidate in candidates:
        scoped[scope_of(candidate.path)].append(candidate)
    issues = {scope.name: scope.issue for scope in SCOPES}
    for name in [scope.name for scope in SCOPES] + ["unscoped"]:
        group = scoped.get(name, [])
        tiers = Counter(c.tier for c in group)
        lines.append(f"scope {name} {issues.get(name, '-')} pool {len(group)} "
                     f"ready {tiers['ready']} review {tiers['review']} blocked {tiers['blocked']} "
                     f"sha256 {hashlib.sha256(rows(group)).hexdigest()}\n")
    by_suite = defaultdict(Counter)
    for candidate in candidates:
        by_suite[suite(candidate.path)][candidate.tier] += 1
    for name, tiers in sorted(by_suite.items()):
        lines.append(f"suite {name} candidates {sum(tiers.values())} ready {tiers['ready']} "
                     f"review {tiers['review']} blocked {tiers['blocked']}\n")
    blockers, reviews = Counter(), Counter()
    for candidate in candidates:
        (blockers if candidate.tier == "blocked" else reviews).update(candidate.reasons)
    for kind, counts in (("blocker", blockers), ("flag", reviews)):
        for reason, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
            lines.append(f"{kind} {reason} {count}\n")
    return "".join(lines).encode()


def consume(pins, candidates, batches):
    """Account for reviewed numbered batches against the remaining pools before registration.

    `batches` maps canonical numbered batch names (`<scope>-<n>`, n of 2 or more)
    to trusted policies. Every pin must
    match the release, follow its original scope's rule and still be a candidate
    in that scope. The batches must be disjoint. Each scope consumes the union
    of its batches. Registered selections and the frozen summary are unchanged.
    """
    pool = {candidate.path: candidate for candidate in candidates}
    taken = {}
    lines = []
    for name, policy in sorted(batches.items()):
        evidence.require(batch(name) and name not in evidence.SELECTIONS,
                         f"not an unregistered numbered batch: {name}")
        tiers = Counter()
        for path in evidence.reviewed(name, VERSION, pins, policy):
            evidence.require(path in pool, f"{name} pin is not a remaining candidate: {path}")
            evidence.require(path not in taken, f"overlapping batch {name}: {path}")
            taken[path] = name
            tiers[pool[path].tier] += 1
        lines.append(f"batch {name} scope {batch(name)} cases {policy.size} "
                     f"ready {tiers['ready']} review {tiers['review']} blocked {tiers['blocked']} "
                     f"sha256 {policy.sha256}\n")
    pools = Counter(scope_of(candidate.path) for candidate in candidates)
    consumed = Counter(scope_of(path) for path in taken)
    for scope in SCOPES:
        if consumed[scope.name]:
            lines.append(f"scope {scope.name} pool {pools[scope.name]} consumed {consumed[scope.name]} "
                         f"remaining {pools[scope.name] - consumed[scope.name]}\n")
    lines.append(f"candidates {len(candidates)} consumed {len(taken)} "
                 f"remaining {len(candidates) - len(taken)}\n")
    return "".join(lines).encode()


def batch_policy(name, manifest, size, sha256):
    """A trusted policy for one unregistered numbered batch, from reviewed values only."""
    evidence.require(batch(name), f"unknown numbered batch: {name}")
    evidence.require(re.fullmatch("[1-9][0-9]*", size) and re.fullmatch("[0-9a-f]{64}", sha256),
                     f"expected a case count and manifest SHA-256 for {name}")
    return evidence.scoped(name, int(size), sha256)._replace(manifest=Path(manifest))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="trusted local php-src repository with the tag")
    parser.add_argument("--list", metavar="SCOPE",
                        help="print SHA-256, path, tier and reasons for one scope, 'unscoped' or 'all'")
    parser.add_argument("--batch", nargs=4, action="append", metavar=("NAME", "MANIFEST", "SIZE", "SHA256"),
                        help="check an unregistered numbered batch, named SCOPE-N with N of 2 or more, "
                             "against its scope's remaining pool")
    args = parser.parse_args()
    if args.list and args.batch:
        parser.error("--list and --batch are exclusive")
    try:
        pins, claimed, candidates = collect(args.repo)
        frozen = HERE / f"php-{VERSION}.candidates"
        text = summary(pins, claimed, candidates)
        if text != frozen.read_bytes():
            raise ValueError(f"candidates differ from frozen {frozen.name}")
        if args.batch:
            names = [name for name, *_ in args.batch]
            evidence.require(len(names) == len(set(names)), "duplicate batch")
            policies = {name: batch_policy(name, *rest) for name, *rest in args.batch}
            sys.stdout.buffer.write(consume(pins, candidates, policies))
            return
        if not args.list:
            sys.stdout.buffer.write(text)
            return
        known = {scope.name for scope in SCOPES} | {"unscoped", "all"}
        if args.list not in known:
            parser.error("unknown scope")
        sys.stdout.buffer.write(rows(c for c in candidates
                                     if args.list in ("all", scope_of(c.path))))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

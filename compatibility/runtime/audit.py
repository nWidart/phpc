"""Audit the stable language differences without overriding the PHPT verdict."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import phpt


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(name, stock, vm):
    """Check all bytes outside the specific runtime readings in reviewed PHPTs."""
    code, expected, err = stock
    require(vm[0] == code and not err and not vm[2], "exit or stderr changed")
    actual = vm[1]
    require(code == (255 if name.startswith("oom_") or name == "gh19983" else 0),
            "unexpected stock exit")
    if name == "gh19983":
        require(expected == actual, "fiber destruction or fatal location changed")
        return {"exact": True}
    if name == "017":
        # Ordinary extensions include Zend OPcache as well as phpc.
        parts = re.split(rb"int\((\d+)\)", expected, maxsplit=2)
        require(len(parts) == 5, "invalid inventory")
        normal, zend = int(parts[1]), int(parts[3])
        parts[1] = b"int(%d)" % (normal + 2)
        parts[3] = b"int(%d)" % (zend + 1)
        require(b"".join(parts) == actual, "unexpected extension inventory or unrelated output")
        return {"php_modules": [normal, normal + 2], "zend_modules": [zend, zend + 1]}
    if name == "memory_get_peak_usage":
        peaks = []
        for output in (expected, actual):
            match = re.fullmatch(rb"int\((\d+)\)\nint\((\d+)\)\nint\((\d+)\)\nbool\(true\)\n", output)
            require(match, "unexpected peak memory output")
            before, real, after = map(int, match.groups())
            require(0 < before <= after <= real, "inconsistent peak memory")
            peaks.append([before, real, after])
        return {"peak_bytes": peaks}
    require(name in ("oom_unserialize_007", "oom_unserialize_008"), "unknown case")
    limits = []
    for output in (expected, actual):
        match = re.fullmatch(rb"\nFatal error: Allowed memory size of (\d+) bytes exhausted "
                             rb"\(tried to allocate (\d+) bytes\) in (.+) on line (\d+)\n", output)
        require(match, "malformed out-of-memory diagnostic")
        limit = int(match[1])
        # Two 32 MiB strings plus the explicit 20 or 40 MiB of headroom.
        minimum = (84 if name.endswith("007") else 104) << 20
        require(minimum < limit < 200 << 20, "wrong dynamic memory limit")
        limits.append(limit)
    require(expected.replace(b"size of %d " % limits[0], b"size of %d " % limits[1], 1) == actual,
            "allocation, path or source line changed")
    return {"limit_bytes": limits}


def audit(options, path):
    observations, result = {}, {}
    status, reason = phpt.run_case(path, options, set(), result, observations)
    require(result.get("run") == "PASS" and "exec" in observations, reason or status)
    sections = phpt.parse(path.read_bytes(), path)
    for outcome in observations.values():
        phpt.check_expectation(sections, outcome[1], Path.cwd(), options.timeout)
    readings = verify(path.stem, observations["stock"], observations["exec"])
    return dict(test=str(path.relative_to(options.root)), strict=status, readings=readings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--php-src", type=Path, required=True, help="trusted release checkout")
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    parser.add_argument("--files", action="store_true", help="move a bundle before execution")
    parser.set_defaults(timeout=60, allow_unlimited_memory=True, allow_large_memory=False,
                        zend_test=None, runtime_includes=False)
    args = parser.parse_args()
    args.local = not args.files
    try:
        args.phpc = args.phpc.resolve(strict=True)
        args.root = args.php_src.resolve(strict=True)
        version = phpt.checked("version", phpt.PHP + ["-r", "echo PHP_VERSION;"], Path.cwd(), 10).decode()
        require(version in ("8.3.38", "8.4.29"), "expected PHP 8.3.38 or 8.4.29")
        paths = []
        for line in (HERE / "upstream.sha256").read_text().splitlines():
            digest, name = line.split()
            if version == "8.3.38" and name.endswith("/gh19983.phpt"):
                continue
            path = args.root / name
            require(path.resolve(strict=True) == path and path.is_relative_to(args.root)
                    and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
                    f"unreviewed or symlinked test {name}")
            paths.append(path)
        require(len(set(paths)) == len(paths) == (4 if version == "8.3.38" else 5), "incomplete selection")
        rows = [audit(args, p) for p in paths]
        print(json.dumps(dict(version=version, files=args.files, results=rows,
                              phpc_sha256=hashlib.sha256(args.phpc.read_bytes()).hexdigest()), indent=2))
    except (OSError, ValueError, phpt.Failure, phpt.Unsupported) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

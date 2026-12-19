"""Diagnose two pinned filename dumps without changing any PHPT verdict."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import phpt

# The exception and its first trace frame both carry the filename.
CASES = {
    "ext/json/tests/json_decode_exceptions.phpt": 2,
    "ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt": 1,
}
# Only the filename fields in these two reviewed dumps contain absolute paths.
DUMP = re.compile(rb'string\(([0-9]+)\) "(/[^"\n]*)"(?=\n)')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inspect(outcome, expected, count):
    code, stdout, stderr = outcome
    require(code == 0 and not stderr, "unexpected exit or stderr")
    fields = DUMP.split(stdout)
    require(len(fields) == 1 + 3 * count, "missing or extra filename")
    for size, name in zip(fields[1::3], fields[2::3]):
        require(name == expected, "wrong filename")
        require(size == str(len(name)).encode(), "wrong filename byte length")
    # Keep every intervening byte, including unrelated string(N) fields.
    return fields[::3]


def audit(options, path, count, rejection):
    observations, result = {}, {}
    status, reason = phpt.run_case(path, options, set(), result, observations)
    result["status"] = status
    verdict = phpt.verdict(result)
    require(result.get("run") == "PASS", reason or "missing run")
    expected_mode = "FAIL" if rejection or options.embedded else "PASS"
    require(result.get("vm") == expected_mode and
            (not options.embedded or result.get("embedded") == expected_mode),
            reason or "unexpected mode result")
    stages = ["stock", "run"]
    if rejection:
        stderr = f"phpc: {rejection}\n".encode()
        error = f"exit 1, stdout b'', stderr {stderr!r}"
        expected = "vm pack " + error
        if options.embedded:
            expected += " | embedded link " + error
        require(reason == expected and verdict == "FAIL", reason or "expected rejection")
    else:
        stages.append("exec")
        if options.embedded:
            stages.append("embedded")
        expected = "EXPECTATION_MATCH" if options.embedded else "PASS"
        require(verdict == expected, reason or "unexpected strict pass")
    require(set(observations) == set(stages), "missing or unexpected execution")

    entry = path.relative_to(options.root).with_suffix(".php")
    suffix = Path("moved/files") / entry.name if options.files else Path("work") / entry
    prefix = os.fsencode(Path(tempfile.gettempdir()).resolve())
    match = DUMP.search(observations["stock"][1])
    require(match and re.fullmatch(re.escape(prefix) + rb"/phpt-[^/]+/" + re.escape(os.fsencode(suffix)),
                                   match[2]), "unexpected stock path")
    physical = match[2]
    virtual = b"/__phpc__/" + os.fsencode(entry.name)
    stock = inspect(observations["stock"], physical, count)
    lengths = {"stock": len(physical)}
    for stage in stages[1:]:
        name = virtual if options.embedded and stage in ("exec", "embedded") else physical
        require(inspect(observations[stage], name, count) == stock, "unrelated output changed")
        lengths[stage] = len(name)
    return dict(strict=status, verdict=verdict, bytes=lengths, rejected=rejection)


def reviewed(root):
    pins = (HERE.parents[1] / "stdlib/upstream.sha256").read_text().splitlines()
    for name in CASES:
        path = root / name
        require(path.resolve(strict=True) == path, f"symlinked input: {name}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        require(f"{digest}  {name}" in pins, f"unreviewed input: {name}")


def matrix(options):
    reviewed(options.root)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        for variant in ("original", "longer root with spaces", "長", "spaced file"):
            directory = base / variant
            directory.mkdir()
            for name, count in CASES.items():
                path = options.root / name
                if variant == "spaced file":
                    # Preserve the suffix required by Reflection's EXPECTF.
                    copy = directory / ("with spaces " + path.name)
                    copy.write_bytes(path.read_bytes())
                    path = copy
                for mode in ("local", "moved", "virtual"):
                    args = argparse.Namespace(**vars(options))
                    args.local = mode == "local"
                    args.files = mode == "moved"
                    args.embedded = mode == "virtual"
                    rejection = None
                    if variant == "spaced file":
                        args.root = directory
                        rejection = "invalid relative PHP module name: " + path.with_suffix(".php").name
                    elif variant == "長" and not args.embedded:
                        rejection = "invalid local root"
                    # The driver creates both work/ and moved/files/ under this parent.
                    previous = tempfile.tempdir
                    try:
                        if variant != "original":
                            tempfile.tempdir = str(directory)
                        row = audit(args, path, count, rejection)
                    finally:
                        tempfile.tempdir = previous
                    yield dict(case=name, variant=variant, mode=mode, **row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--php-src", dest="root", type=Path, required=True)
    parser.add_argument("--phpc", type=Path, required=True)
    parser.set_defaults(timeout=30, runtime_includes=False, zend_test=None,
                        allow_unlimited_memory=False, allow_large_memory=False)
    args = parser.parse_args()
    try:
        args.root = args.root.resolve(strict=True)
        args.phpc = args.phpc.resolve(strict=True)
        runtime = os.environ.get("PHPC_EMBED_RUNTIME")
        sdk = phpt.fingerprint.embedded(phpt.checked, HERE, args.timeout, runtime, False)
        cli = phpt.fingerprint.runtime(phpt.checked, HERE, args.timeout)
        del cli["php"]
        require(cli == sdk["runtime"] and cli["version"] == "8.4.29", "put PHP 8.4.29 SDK bin first on PATH")
        print(json.dumps(dict(phpc_sha256=phpt.fingerprint.sha256(args.phpc), sdk=sdk,
                              observations=list(matrix(args))), indent=2))
    except (OSError, ValueError, phpt.Failure, phpt.Unsupported) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

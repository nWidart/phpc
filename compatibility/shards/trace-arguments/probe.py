"""Verify truncated path arguments in three relocated Zend stack traces.

This diagnostic never changes a PHPT verdict. It renders each pinned EXPECTF
at the exact physical or virtual path, recomputes the truncated trace
argument in bytes the way Zend does, and compares the raw streams.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import phpt

# zend.exception_string_param_max_len defaults to 15 bytes.
LIMIT = 15


def escape(data):
    # smart_str_append_escaped() in Zend/zend_smart_str.c.
    named = {0x0A: b"n", 0x0D: b"r", 0x09: b"t", 0x0C: b"f", 0x0B: b"v", 0x5C: b"\\", 0x1B: b"e"}
    out = bytearray()
    for c in data:
        if c < 32 or c == 0x5C or c > 126:
            out += b"\\" + named.get(c, b"x%02X" % c)
        else:
            out.append(c)
    return bytes(out)


def truncated(path):
    # smart_str_append_truncated(): cut bytes, escape them, then add the ellipsis.
    return escape(path[:LIMIT]) + (b"..." if len(path) > LIMIT else b"")


def parent(path):
    return path[:path.rindex(b"/") + 1]


def bug29896(path):
    # Handler frame at the undefined variable, then the two callers.
    return (path, 11, truncated(path), 11, path, 16, path, 19)


def bug61767(path):
    frame = (path, 13, path, 2, truncated(path))
    return (parent(path), 13, *frame, parent(path), 13, path, 13, *frame, parent(path), 13)


def bug64960(path):
    directory = parent(path)
    return (directory, path, 20, path, 20, directory, path, 17, truncated(path), directory, directory)


# Each reviewed EXPECTF uses only %d and %s. Fill every slot independently
# of the candidate, including the ones that do not change with relocation.
# Values: pinning shard, exit, trace arguments, slot values and the bytes PHPT
# trimming removed before the section. The CLI starts a displayed error with
# a newline, and bug64960 prints that error first.
CASES = {
    "Zend/tests/bug29896.phpt": ("zend-bugs-low", 0, 1, bug29896, b""),
    "Zend/tests/bug61767.phpt": ("zend-bugs-high", 255, 2, bug61767, b""),
    "Zend/tests/bug64960.phpt": ("zend-bugs-high", 255, 1, bug64960, b"\n"),
}
# The file argument follows the truncated message and precedes the line.
ARGUMENT = re.compile(rb"^#\d+ .*\((?:2|8), '[^'\n]*', '([^'\n]*)', \d+\)$", re.M)
FRAME = re.compile(rb"^#\d+ (/[^\n(]*)\(\d+\): ", re.M)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inspect(outcome, expected_exit, count, path, expected_stdout):
    code, stdout, stderr = outcome
    require(code == expected_exit and not stderr, "unexpected exit or stderr")
    arguments = ARGUMENT.findall(stdout)
    want = truncated(path)
    require(len(arguments) == count, "wrong number of trace arguments")
    require(all(argument == want for argument in arguments), "wrong truncated argument")
    require(stdout == expected_stdout, "unexpected transcript")
    return [argument.decode("ascii") for argument in arguments]


def raw(outcome):
    code, stdout, stderr = outcome
    return dict(exit=code, stdout=base64.b64encode(stdout).decode(), stderr=base64.b64encode(stderr).decode(),
                sha256=hashlib.sha256(b"%d\0" % code + stdout + b"\0" + stderr).hexdigest())


def audit(options, path, case, rejection):
    _, expected_exit, count, fields, lead = case
    observations, result = {}, {}
    status, reason = phpt.run_case(path, options, set(), result, observations)
    result["status"] = status
    verdict = phpt.verdict(result)
    stages = ["stock", "run"]
    if not rejection:
        stages.append("exec")
        if options.embedded:
            stages.append("embedded")
    require(set(observations) == set(stages), reason or "missing or unexpected execution")

    entry = path.relative_to(options.root).with_suffix(".php")
    suffix = Path("moved/files") / entry.name if options.files else Path("work") / entry
    prefix = os.fsencode(Path(tempfile.gettempdir()).resolve())
    stock = observations["stock"]
    frames = set(FRAME.findall(stock[1]))
    staged = re.escape(prefix) + rb"/phpt-[^/]+/" + re.escape(os.fsencode(suffix))
    require(len(frames) == 1 and re.fullmatch(staged, next(iter(frames))), "unexpected stock path")
    physical = frames.pop()
    virtual = b"/__phpc__/" + os.fsencode(entry.name)
    template = phpt.parse(path.read_bytes())["EXPECTF"]
    stage_rows = {}
    for stage in stages:
        name = virtual if options.embedded and stage in ("exec", "embedded") else physical
        outcome = observations[stage]
        # Render the oracle at this exact path. Never rewrite an observed stream.
        try:
            arguments = inspect(outcome, expected_exit, count, name, lead + template % fields(name))
        except ValueError as exc:
            raise ValueError(f"{stage}: {exc}") from exc
        row = dict(path=name.decode(), path_bytes=len(name), kept_bytes=min(LIMIT, len(name)),
                   arguments=arguments, raw_equal=outcome == stock, raw=raw(outcome))
        if name == virtual:
            # The driver maps /__phpc__ to the directory that held the entry.
            # This translation is kept only as a labelled preview.
            # It cannot reconstruct a prefix that Zend has already cut.
            preview = phpt.VM_ROOT.sub(lambda _: parent(physical)[:-1], outcome[1])
            row["normalized_preview"] = dict(arguments=[a.decode("utf-8", "backslashreplace")
                                                        for a in ARGUMENT.findall(preview)],
                                             equal_to_stock=preview == stock[1])
        stage_rows[stage] = row

    require(result.get("run") == "PASS", reason or "missing run")
    expected_mode = "FAIL" if rejection or options.embedded else "PASS"
    require(result.get("vm") == expected_mode and
            (not options.embedded or result.get("embedded") == expected_mode),
            reason or "unexpected mode result")
    if rejection:
        stderr = f"phpc: {rejection}\n".encode()
        require(reason == f"vm pack exit 1, stdout b'', stderr {stderr!r}" and verdict == "FAIL",
                reason or "expected rejection")
        diagnosis = "rejected"
    else:
        expected = "EXPECTATION_MATCH" if options.embedded else "PASS"
        require(verdict == expected, reason or "unexpected strict pass")
        diagnosis = "exact" if all(row["raw_equal"] for row in stage_rows.values()) else "path representation"
    return dict(strict=status, verdict=verdict, diagnosis=diagnosis, reason=reason, rejected=rejection,
                modes={mode: result[mode] for mode in phpt.modes(options.embedded)}, stages=stage_rows)


def reviewed(root):
    for name, (shard, *_) in CASES.items():
        pins = (HERE.parent / shard / "php-8.4.29.sha256").read_text().splitlines()
        path = root / name
        require(path.resolve(strict=True) == path, f"symlinked input: {name}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        require(f"{digest}  {name}" in pins, f"unreviewed input: {name}")


def parents(base):
    # Default: the system temporary directory, whose first 15 bytes are fixed.
    # Short and multibyte parents sit directly under /private/tmp, so the cut
    # falls inside the random name or splits the three-byte UTF-8 for 長.
    long = base / ("longer root with spaces " * 4).strip()
    long.mkdir()
    yield "default", base
    yield "long", long
    for label, start in (("short", "s"), ("multibyte", "長")):
        yield label, Path(tempfile.mkdtemp(prefix=start, dir="/private/tmp")).resolve()


def matrix(options):
    reviewed(options.root)
    with tempfile.TemporaryDirectory() as tmp:
        for variant, directory in parents(Path(tmp).resolve()):
            try:
                for name, case in CASES.items():
                    path = options.root / name
                    for mode in ("local", "moved", "virtual"):
                        args = argparse.Namespace(**vars(options))
                        args.local = mode == "local"
                        args.files = mode == "moved"
                        args.embedded = mode == "virtual"
                        rejection = "invalid local root" if variant == "multibyte" and not args.embedded else None
                        # The driver creates both work/ and moved/files/ under this parent.
                        previous = tempfile.tempdir
                        try:
                            tempfile.tempdir = str(directory)
                            row = audit(args, path, case, rejection)
                        except ValueError as exc:
                            raise ValueError(f"{name} ({variant}, {mode}): {exc}") from exc
                        finally:
                            tempfile.tempdir = previous
                        yield dict(case=name, variant=variant, parent=str(directory), mode=mode, **row)
            finally:
                if directory.parent == Path("/private/tmp"):
                    shutil.rmtree(directory)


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

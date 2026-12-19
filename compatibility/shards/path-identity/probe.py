"""Verify nine pinned filename diagnostics without changing any PHPT verdict."""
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


def closure_fields(path, line, scope=None):
    # EXPECTF prints the name, the file, then the line in a Closure object.
    owner = path if scope is None else scope
    name = b"{closure:%s:%d}" % (owner, line)
    return len(name), owner, line, len(path), path, line


def private_property(path):
    # Object IDs, closure, fatal error site and "thrown in" site.
    return (1, 2, *closure_fields(path, 9, b"foo::x()"), path, 20, path, 20)


def constructor(path):
    fields = closure_fields(path, 8, b"foo::__construct()")
    return (1, 2, *fields, 2, *fields, 1)


def recursive(path):
    return (1, *closure_fields(path, 3))


def backtrace(path):
    # Two dumped frames, the printed frame, throw site and exception trace.
    return (len(path), path, path, len(path), path, path, 6, path, 10)


def nested_static(path):
    # Object IDs, the outer closure, then the inner closure held in a static.
    # The inner name embeds the complete outer name, so it repeats the path.
    outer = closure_fields(path, 3)
    inner = closure_fields(path, 7, b"{closure:%s:3}" % path)
    return (1, *outer, 2, *inner)


def parameter(path):
    # The pinned template supplies the name's line. Fill the rest.
    size, owner, _, length, file, line = closure_fields(path, 2)
    return (size, owner, length, file, line)


def json_exception(path):
    return (len(path), path, 4, len(path), path, 4)


def reflection(path):
    # The pinned template supplies the literal suffix after %s.
    return (len(path), path.removesuffix(b"ReflectionClass_FileInfo_basic.php"))


# Each reviewed EXPECTF uses only %d and %s. Fill every slot independently
# of the candidate, including the ones that do not change with relocation.
CASES = {
    "ext/json/tests/json_decode_exceptions.phpt": (0, json_exception),
    "ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt": (0, reflection),
    "Zend/tests/closure_020.phpt": (255, private_property),
    "Zend/tests/closure_026.phpt": (0, constructor),
    "Zend/tests/closure_034.phpt": (0, recursive),
    "Zend/tests/closure_035.phpt": (0, recursive),
    "Zend/tests/named_params/backtrace.phpt": (0, backtrace),
    "Zend/tests/call_user_func_003.phpt": (0, nested_static),
    "Zend/tests/closure_066.phpt": (0, parameter),
}
DUMP = re.compile(rb'^ *string\(([0-9]+)\) "([^\n]*)"$', re.M)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inspect(outcome, expected_exit, expected_stdout):
    code, stdout, stderr = outcome
    require(code == expected_exit and not stderr, "unexpected exit or stderr")
    lengths = []
    for size, value in DUMP.findall(stdout):
        require(size == str(len(value)).encode(), "wrong string byte length")
        lengths.append(len(value))
    require(lengths and stdout == expected_stdout, "unexpected transcript")
    return lengths


def audit(options, path, case, rejection):
    expected_exit, fields = case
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
    physical = next((value for _, value in DUMP.findall(stock[1]) if value.startswith(b"/")), None)
    staged = re.escape(prefix) + rb"/phpt-[^/]+/" + re.escape(os.fsencode(suffix))
    require(physical and re.fullmatch(staged, physical), "unexpected stock path")
    virtual = b"/__phpc__/" + os.fsencode(entry.name)
    template = phpt.parse(path.read_bytes())["EXPECTF"]
    lengths, dumps, raw_equal = {}, {}, {}
    for stage in stages:
        name = virtual if options.embedded and stage in ("exec", "embedded") else physical
        # Render the oracle at this exact path. Never rewrite an observed stream.
        expected = template % fields(name)
        try:
            dumps[stage] = inspect(observations[stage], expected_exit, expected)
        except ValueError as exc:
            raise ValueError(f"{stage}: {exc}") from exc
        lengths[stage] = len(name)
        raw_equal[stage] = observations[stage] == stock

    require(result.get("run") == "PASS", reason or "missing run")
    expected_mode = "FAIL" if rejection or options.embedded else "PASS"
    require(result.get("vm") == expected_mode and
            (not options.embedded or result.get("embedded") == expected_mode),
            reason or "unexpected mode result")
    if rejection:
        stderr = f"phpc: {rejection}\n".encode()
        error = f"exit 1, stdout b'', stderr {stderr!r}"
        expected = "vm pack " + error
        if options.embedded:
            expected += " | embedded link " + error
        require(reason == expected and verdict == "FAIL", reason or "expected rejection")
        diagnosis = "rejected"
    else:
        expected = "EXPECTATION_MATCH" if options.embedded else "PASS"
        require(verdict == expected, reason or "unexpected strict pass")
        diagnosis = "exact" if all(raw_equal.values()) else "path representation"
    return dict(strict=status, verdict=verdict, diagnosis=diagnosis, stock_exit=stock[0], bytes=lengths,
                dump_bytes=dumps, raw_equal=raw_equal, rejected=rejection,
                modes={mode: result[mode] for mode in phpt.modes(options.embedded)})


def reviewed(root):
    stdlib = (HERE.parents[1] / "stdlib/upstream.sha256").read_text().splitlines()
    zend = [line for shard in ("zend-calls", "zend-invocation")
            for line in (HERE.parent / shard / "php-8.4.29.sha256").read_text().splitlines()]
    for name in CASES:
        pins = zend if name.startswith("Zend/") else stdlib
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
            for name, case in CASES.items():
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
                        row = audit(args, path, case, rejection)
                    except ValueError as exc:
                        raise ValueError(f"{name} ({variant}, {mode}): {exc}") from exc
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

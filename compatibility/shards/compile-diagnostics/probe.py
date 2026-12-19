"""Check pinned PHP 8.4 call and object diagnostics without awarding execution credit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

COMPAT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(COMPAT), str(COMPAT / "census")]
import evidence
import phpt

VERSION = "8.4.29"
TIMEOUT = 30
# Many EXPECTF templates use %d for the line. Pin each source location.
CALL_LINES = {
    "Zend/tests/arg_unpack/positional_arg_after_unpack_error.phpt": 3,
    "Zend/tests/named_params/attributes_duplicate_named_param.phpt": 4,
    "Zend/tests/named_params/attributes_positional_after_named.phpt": 7,
    "Zend/tests/named_params/positional_after_named.phpt": 3,
    "Zend/tests/named_params/unpack_and_named_2.phpt": 3,
    "Zend/tests/variadic/illegal_variadic_override_ref.phpt": 8,
}
OBJECT_LINES = {
    "Zend/tests/ctor_promotion_abstract.phpt": 4,
    "Zend/tests/ctor_promotion_additional_modifiers.phpt": 4,
    "Zend/tests/ctor_promotion_callable_type.phpt": 4,
    "Zend/tests/ctor_promotion_free_function.phpt": 3,
    "Zend/tests/ctor_promotion_interface.phpt": 4,
    "Zend/tests/ctor_promotion_not_a_ctor.phpt": 4,
    "Zend/tests/ctor_promotion_null_default.phpt": 4,
    "Zend/tests/ctor_promotion_repeated_prop.phpt": 6,
    "Zend/tests/ctor_promotion_variadic.phpt": 4,
    "Zend/tests/property_hooks/backed_invariant.phpt": 7,
    "Zend/tests/property_hooks/get_by_ref_backed.phpt": 7,
    "Zend/tests/property_hooks/set_by_ref.phpt": 5,
    "Zend/tests/property_hooks/set_value_parameter_type_variance_001.phpt": 5,
    "Zend/tests/property_hooks/set_value_parameter_type_variance_002.phpt": 5,
    "Zend/tests/property_hooks/set_value_parameter_type_variance_005.phpt": 5,
    "Zend/tests/property_hooks/set_variadic.phpt": 5,
    "Zend/tests/readonly_classes/readonly_class_property3.phpt": 5,
    "Zend/tests/readonly_props/promotion_error1.phpt": 4,
    "Zend/tests/type_declarations/typed_properties_006.phpt": 6,
    "Zend/tests/type_declarations/typed_properties_007.phpt": 9,
    "Zend/tests/type_declarations/typed_properties_008.phpt": 6,
    "Zend/tests/type_declarations/typed_properties_013.phpt": 3,
    "Zend/tests/type_declarations/typed_properties_014.phpt": 3,
    "Zend/tests/type_declarations/typed_properties_015.phpt": 3,
    "Zend/tests/type_declarations/typed_properties_017.phpt": 3,
    "Zend/tests/type_declarations/typed_properties_025.phpt": 4,
}


def read_cases(root, pins, lines):
    for name, line in lines.items():
        path = root / name
        if name not in pins or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(f"unreviewed or symlinked path: {name}")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != pins[name]:
            raise ValueError(f"changed input: {name}")
        sections = phpt.parse(raw)
        if set(sections) != {"TEST", "FILE", "EXPECTF"}:
            raise ValueError(f"unexpected sections: {name}")
        yield name, sections, line


def inputs(root):
    inventory = evidence.inventory(root, VERSION)
    calls = evidence.reviewed("zend-calls", VERSION, inventory)
    objects = evidence.reviewed("zend-objects", VERSION, inventory)
    # Finish checking both groups before running even the valid control.
    return [*read_cases(root, calls, CALL_LINES), *read_cases(root, objects, OBJECT_LINES)]


def exact(stage, actual, expected):
    for index, field in enumerate(("exit", "stdout", "stderr")):
        if actual[index] != expected[index]:
            raise ValueError(f"{stage}: {field} mismatch")


def check_stock(entry, sections, line, stock, lint):
    phpt.check_transcript(sections, stock, entry.parent, TIMEOUT)
    match = re.fullmatch(rb"((?:Fatal|Parse) error): ([^%\r\n]+) in %s on line (%d|[0-9]+)",
                         sections["EXPECTF"].strip())
    if not match:
        raise ValueError("unexpected diagnostic template")
    kind, message, location = match.groups()
    if location not in (b"%d", str(line).encode()):
        raise ValueError("pinned line differs from EXPECTF")
    # Keep the leading CLI newline, absolute filename and line number intact.
    diagnostic = b"\n%s: %s in %s on line %d\n" % (kind, message, os.fsencode(entry), line)
    exact("stock", stock, (255, diagnostic, b""))
    exact("lint", lint, (255, diagnostic + b"Errors parsing %s\n" % os.fsencode(entry), b""))
    return kind.decode()


def audit(phpc, name, sections, line):
    with tempfile.TemporaryDirectory(prefix="diagnostic-") as tmp:
        base = Path(tmp).resolve()
        entry = base / Path(name).with_suffix(".php")
        entry.parent.mkdir(parents=True)
        entry.write_bytes(sections["FILE"])
        stock = phpt.invoke("stock", [*phpt.PHP, "-f", entry, "--"], entry.parent, TIMEOUT)
        lint = phpt.invoke("lint", [*phpt.PHP, "-l", entry], entry.parent, TIMEOUT)
        kind = check_stock(entry, sections, line, stock, lint)
        stages = {
            "run": [phpc, "run", entry],
            "pack": [phpc, "pack", entry, base / "test.vm"],
            "link": [phpc, "standalone", "--embedded", entry, base / "application"],
        }
        for stage, command in stages.items():
            actual = phpt.invoke(stage, command, entry.parent, TIMEOUT)
            exact(stage, actual, stock)
            if stage != "run" and os.path.lexists(command[-1]):
                raise ValueError(f"{stage}: artifact published on rejection")
        return dict(test=name, kind=kind, line=line, exit=stock[0], lint="rejected",
                    run="match", pack="match", link="match", artifacts=0)


def control(phpc):
    # A nonzero program exit must not be mistaken for a packaging failure.
    with tempfile.TemporaryDirectory(prefix="control-") as tmp:
        root = Path(tmp).resolve()
        entry, bundle, binary = root / "valid.php", root / "valid.vm", root / "application"
        entry.write_bytes(b'<?php class Status { function __construct(public int $code) {} }\n'
                          b'echo "control\\n"; exit((new Status(255))->code);')
        expected = (255, b"control\n", b"")
        exact("lint control", phpt.invoke("lint", [*phpt.PHP, "-l", entry], root, TIMEOUT),
              (0, b"No syntax errors detected in %s\n" % os.fsencode(entry), b""))
        exact("stock control", phpt.invoke("stock", [*phpt.PHP, "-f", entry, "--"], root, TIMEOUT),
              expected)
        exact("run control", phpt.invoke("run", [phpc, "run", entry], root, TIMEOUT), expected)
        phpt.checked("pack", [phpc, "pack", entry, bundle], root, TIMEOUT)
        phpt.checked("link", [phpc, "standalone", "--embedded", entry, binary], root, TIMEOUT)
        entry.unlink()
        exact("VM control", phpt.invoke("exec", [phpc, "exec", bundle], root, TIMEOUT), expected)
        exact("embedded control", phpt.invoke("embedded", [binary], root, TIMEOUT), expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--php-src", type=Path, required=True)
    parser.add_argument("--phpc", type=Path, required=True)
    args = parser.parse_args()
    if not os.environ.get("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to the full SDK installation")
    try:
        cases = inputs(args.php_src.resolve(strict=True))
        phpc = args.phpc.resolve(strict=True)
        sdk = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve(strict=True)
        os.environ["PHPC_EMBED_RUNTIME"] = str(sdk)
        os.environ["PATH"] = str(sdk / "bin") + os.pathsep + os.environ["PATH"]
        info = phpt.fingerprint.embedded(phpt.checked, COMPAT, TIMEOUT, sdk, False)
        runtime = phpt.fingerprint.runtime(phpt.checked, COMPAT, TIMEOUT)
        del runtime["php"]
        if runtime != info["runtime"] or runtime["version"] != VERSION:
            raise ValueError("expected the matching PHP 8.4.29 SDK CLI")
        report = dict(phpc_sha256=phpt.fingerprint.sha256(phpc), sdk=info["version"],
                      sdk_fingerprint=hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest(),
                      control="matched exit 255 after execution", diagnostics=[])
    except (OSError, ValueError, subprocess.CalledProcessError, phpt.Failure, phpt.Unsupported) as exc:
        parser.error(str(exc))

    name = "valid control"
    try:
        control(phpc)
        for name, sections, line in cases:
            report["diagnostics"].append(audit(phpc, name, sections, line))
    except (OSError, ValueError, phpt.Failure) as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

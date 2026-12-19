"""Check pinned PHP 8.4 compile diagnostics without awarding execution credit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

COMPAT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(COMPAT), str(COMPAT / "census"), str(COMPAT / "ci")]
import evidence
import phpt
import reviewed

VERSION = "8.4.29"
TIMEOUT = 30
ENTRY = "<entry>"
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
# The 15 selections registered at the 20% checkpoint (#274).
CHECKPOINT = (
    "array-transforms", "class-semantics", "date-arithmetic", "dom-nodes", "language-values",
    "lazy-objects", "property-hooks", "reflection-api", "spl-iterators", "sqlite-values",
    "string-formats", "trait-composition", "zend-dimensions", "zend-invocation", "zend-names",
)
# The CI gate compares only previews of these outputs. Freeze the table this
# probe reads from it, so a change there cannot silently change this check.
EXTENDED_SIZE = 213
EXTENDED_SHA256 = "e52ed7d1635bb1000a7ee9d6d62bc708bf6092b708d7ec8d373d3a2a05dfa647"
DIAGNOSTIC = re.compile(r"\n([A-Z][a-z]+(?: error)?): .*? in " + re.escape(ENTRY) + r" on line ([0-9]+)\n")


def extended():
    """Return the complete expected stdout of each case, with ENTRY for the filename."""
    table = {name: f"\n{kind} error: {message} in {ENTRY} on line {line}\n"
             for name, (kind, line, message) in reviewed.COMPILE_ERRORS.items()}
    # A prior declaration or a warning repeats the staged filename.
    table.update(reviewed.MULTI_LOCATION)
    digest = hashlib.sha256(json.dumps(table, sort_keys=True).encode()).hexdigest()
    if len(table) != EXTENDED_SIZE or digest != EXTENDED_SHA256:
        raise ValueError("changed extended diagnostic table")
    return table


def read_case(root, pins, name):
    path = root / name
    if name not in pins or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"unreviewed or symlinked path: {name}")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pins[name]:
        raise ValueError(f"changed input: {name}")
    sections = phpt.parse(raw)
    if set(sections) != {"TEST", "FILE", "EXPECTF"}:
        raise ValueError(f"unexpected sections: {name}")
    return sections


def original(sections, line):
    # The original 32 must match one diagnostic in EXPECTF with a fixed line.
    match = re.fullmatch(rb"((?:Fatal|Parse) error): ([^%\r\n]+) in %s on line (%d|[0-9]+)",
                         sections["EXPECTF"].strip())
    if not match:
        raise ValueError("unexpected diagnostic template")
    kind, message, location = match.groups()
    if location not in (b"%d", str(line).encode()):
        raise ValueError("pinned line differs from EXPECTF")
    return f"\n{kind.decode()}: {message.decode()} in {ENTRY} on line {line}\n"


def inputs(root):
    inventory = evidence.inventory(root, VERSION)
    cases = []
    for group, lines in (("zend-calls", CALL_LINES), ("zend-objects", OBJECT_LINES)):
        pins = evidence.reviewed(group, VERSION, inventory)
        for name, line in lines.items():
            sections = read_case(root, pins, name)
            cases.append((name, group, sections, original(sections, line)))
    manifests = {group: evidence.reviewed(group, VERSION, inventory) for group in CHECKPOINT}
    for name, template in extended().items():
        owners = [group for group, pins in manifests.items() if name in pins]
        if len(owners) != 1:
            raise ValueError(f"unreviewed or ambiguous path: {name}")
        cases.append((name, owners[0], read_case(root, manifests[owners[0]], name), template))
    # Finish checking every input before running even the valid control.
    return cases


def exact(stage, actual, expected):
    for index, field in enumerate(("exit", "stdout", "stderr")):
        if actual[index] != expected[index]:
            raise ValueError(f"{stage}: {field} mismatch")


def tree(root):
    return set(root.rglob("*"))


def verify(phpc, base, entry, sections, template, scratch):
    stock = phpt.invoke("stock", [*phpt.PHP, "-f", entry, "--"], entry.parent, TIMEOUT)
    lint = phpt.invoke("lint", [*phpt.PHP, "-l", entry], entry.parent, TIMEOUT)
    phpt.check_transcript(sections, stock, entry.parent, TIMEOUT)
    # Keep the leading CLI newline, every absolute filename and line intact.
    diagnostic = os.fsencode(template.replace(ENTRY, str(entry)))
    exact("stock", stock, (255, diagnostic, b""))
    # php -l appends one trailer naming the file. Nothing else differs.
    exact("lint", lint, (255, diagnostic + b"Errors parsing %s\n" % os.fsencode(entry), b""))
    stages = {
        "run": [phpc, "run", entry],
        "pack": [phpc, "pack", entry, base / "test.vm"],
        "link": [phpc, "standalone", "--embedded", entry, base / "application"],
    }
    for stage, command in stages.items():
        before = tree(scratch)
        actual = phpt.invoke(stage, command, entry.parent, TIMEOUT)
        exact(stage, actual, stock)
        if stage != "run" and os.path.lexists(command[-1]):
            raise ValueError(f"{stage}: artifact published on rejection")
        if tree(scratch) != before:
            raise ValueError(f"{stage}: residual path after rejection")


def audit(phpc, name, selection, sections, template, scratch):
    with tempfile.TemporaryDirectory(prefix="diagnostic-", dir=scratch) as tmp:
        base = Path(tmp).resolve()
        entry = base / Path(name).with_suffix(".php")
        entry.parent.mkdir(parents=True)
        entry.write_bytes(sections["FILE"])
        verify(phpc, base, entry, sections, template, scratch)
        kind, line = DIAGNOSTIC.findall(template)[-1]
        return dict(test=name, selection=selection, kind=kind, line=int(line), exit=255,
                    lint="rejected", run="match", pack="match", link="match", artifacts=0)


def control(phpc, scratch):
    # A nonzero program exit must not be mistaken for a packaging failure.
    with tempfile.TemporaryDirectory(prefix="control-", dir=scratch) as tmp:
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


def impostor(phpc, scratch):
    # A valid script can print a diagnostic and exit 255. Only lint exposes it.
    with tempfile.TemporaryDirectory(prefix="impostor-", dir=scratch) as tmp:
        base = Path(tmp).resolve()
        entry = base / "valid" / "impostor.php"
        entry.parent.mkdir()
        entry.write_bytes(b'<?php echo "\\nFatal error: Impostor in ", __FILE__, " on line 1\\n";\n'
                          b'exit(255);\n')
        sections = {"TEST": b"impostor", "FILE": entry.read_bytes(),
                    "EXPECTF": b"Fatal error: Impostor in %s on line 1"}
        exact("lint impostor", phpt.invoke("lint", [*phpt.PHP, "-l", entry], entry.parent, TIMEOUT),
              (0, b"No syntax errors detected in %s\n" % os.fsencode(entry), b""))
        try:
            verify(phpc, base, entry, sections, f"\nFatal error: Impostor in {ENTRY} on line 1\n", scratch)
        except ValueError as exc:
            if str(exc) == "lint: exit mismatch":
                return
            raise
        raise ValueError("impostor accepted as a compile diagnostic")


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
                      control="matched exit 255 after execution",
                      impostor="valid exit 255 rejected by lint", diagnostics=[])
    except (OSError, ValueError, subprocess.CalledProcessError, phpt.Failure, phpt.Unsupported) as exc:
        parser.error(str(exc))

    # Route every temporary file of every child here, so the residue check
    # also sees intermediate output outside the destination directory.
    scratch = Path(tempfile.mkdtemp(prefix="compile-diagnostics-")).resolve()
    os.environ["TMPDIR"] = str(scratch)
    tempfile.tempdir = str(scratch)
    name = "valid control"
    try:
        control(phpc, scratch)
        name = "impostor control"
        impostor(phpc, scratch)
        for name, selection, sections, template in cases:
            report["diagnostics"].append(audit(phpc, name, selection, sections, template, scratch))
    except (OSError, ValueError, phpt.Failure) as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(scratch)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

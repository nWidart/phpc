"""Check six pinned PHP 8.4 compilation diagnostics without awarding execution credit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

COMPAT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(COMPAT), str(COMPAT / "census")]
import evidence
import phpt

VERSION = "8.4.29"
TIMEOUT = 30
# EXPECTF permits any line number. Keep the actual source locations explicit.
LINES = {
    "Zend/tests/arg_unpack/positional_arg_after_unpack_error.phpt": 3,
    "Zend/tests/named_params/attributes_duplicate_named_param.phpt": 4,
    "Zend/tests/named_params/attributes_positional_after_named.phpt": 7,
    "Zend/tests/named_params/positional_after_named.phpt": 3,
    "Zend/tests/named_params/unpack_and_named_2.phpt": 3,
    "Zend/tests/variadic/illegal_variadic_override_ref.phpt": 8,
}


def inputs(root):
    pins = evidence.reviewed("zend-calls", VERSION, evidence.inventory(root, VERSION))
    cases = {}
    for name in LINES:
        path = root / name
        if name not in pins or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(f"unreviewed or symlinked path: {name}")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != pins[name]:
            raise ValueError(f"changed input: {name}")
        sections = phpt.parse(raw)
        if set(sections) != {"TEST", "FILE", "EXPECTF"}:
            raise ValueError(f"unexpected sections: {name}")
        cases[name] = sections
    return cases


def exact(stage, actual, expected):
    for index, field in enumerate(("exit", "stdout", "stderr")):
        if actual[index] != expected[index]:
            raise ValueError(f"{stage}: {field} mismatch")


def check_stock(entry, sections, line, stock, lint):
    phpt.check_transcript(sections, stock, entry.parent, TIMEOUT)
    expected = sections["EXPECTF"].strip()
    if not expected.startswith(b"Fatal error: ") or not expected.endswith(b" in %s on line %d"):
        raise ValueError("unexpected diagnostic template")
    # Keep the leading CLI newline, absolute filename and line number intact.
    diagnostic = b"\n" + expected % (os.fsencode(entry), line) + b"\n"
    exact("stock", stock, (255, diagnostic, b""))
    exact("lint", lint, (255, diagnostic + b"Errors parsing %s\n" % os.fsencode(entry), b""))


def audit(phpc, name, sections, line):
    with tempfile.TemporaryDirectory(prefix="diagnostic-") as tmp:
        base = Path(tmp).resolve()
        entry = base / Path(name).with_suffix(".php")
        entry.parent.mkdir(parents=True)
        entry.write_bytes(sections["FILE"])
        stock = phpt.invoke("stock", [*phpt.PHP, "-f", entry, "--"], entry.parent, TIMEOUT)
        lint = phpt.invoke("lint", [*phpt.PHP, "-l", entry], entry.parent, TIMEOUT)
        check_stock(entry, sections, line, stock, lint)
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
        return dict(test=name, line=line, exit=stock[0], lint="rejected",
                    run="match", pack="match", link="match", artifacts=0)


def control(phpc):
    # A nonzero program exit must not be mistaken for a packaging failure.
    with tempfile.TemporaryDirectory(prefix="control-") as tmp:
        root = Path(tmp).resolve()
        entry, bundle, binary = root / "valid.php", root / "valid.vm", root / "application"
        entry.write_bytes(b'<?php echo "control\\n"; exit(255);')
        expected = (255, b"control\n", b"")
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
        for name, sections in cases.items():
            report["diagnostics"].append(audit(phpc, name, sections, LINES[name]))
    except (OSError, ValueError, phpt.Failure) as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

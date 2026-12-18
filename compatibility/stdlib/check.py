"""Run one standard library selection through phpt.py and check its JSON report."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ci"))
from compare import validate


def reviewed(root):
    pins = {}
    for line in (HERE / "upstream.sha256").read_text().splitlines():
        digest, name = line.split()
        path = root / name
        if (name in pins or not name.startswith("ext/") or path.suffix != ".phpt"
                or path.resolve(strict=True) != path or not path.is_file()):
            raise ValueError(f"invalid or symlinked test: {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"unreviewed contents: {name}")
        pins[name] = digest
    if len(pins) != 64:
        raise ValueError("expected 64 distinct upstream tests")
    return pins


def controls_detected(rows):
    wrong, rejected = rows["wrong.phpt"], rows["redeclare.phpt"]
    return (wrong["status"] == "FAIL"
            and wrong.get("reason", "").startswith("stock EXPECT mismatch")
            and not {"stock_exit", "run", "vm"}.intersection(wrong)
            and rejected["status"] == "FAIL" and rejected.get("stock_exit") == 255
            and rejected.get("run") == "PASS" and rejected.get("vm") == "FAIL"
            and rejected.get("pack_diagnostic") == "MATCH")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument("--php-src", type=Path, help="reviewed upstream selection, local VM by default")
    suite.add_argument("--controls", action="store_true", help="verify two intentional failures")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--files", action="store_true", help="move a file-backed bundle before execution")
    mode.add_argument("--virtual", action="store_true", help="use virtual paths even for upstream tests")
    mode.add_argument("--embedded", action="store_true", help="compare virtual VM and linked execution")
    parser.add_argument("--baseline", choices=("host", "sdk"), default="host",
                        help="reference PHP for embedded runs")
    parser.add_argument("--auto-extensions", action="store_true", help="select linked extensions per case")
    parser.add_argument("--phpc", type=Path, help="compiler executable")
    args = parser.parse_args()
    command = [sys.executable, HERE.parent / "phpt.py", "--timeout", "45", "--json"]
    if args.auto_extensions and not args.embedded:
        parser.error("--auto-extensions requires --embedded")
    if args.baseline == "sdk" and not (args.embedded and os.environ.get("PHPC_EMBED_RUNTIME")):
        parser.error("--baseline sdk requires --embedded and PHPC_EMBED_RUNTIME")
    if args.controls and args.embedded:
        parser.error("compile rejection controls require a VM-only comparison")
    if args.phpc:
        command.extend(["--phpc", args.phpc])
    if args.embedded:
        command.append("--embedded")
    command.extend(["--baseline", args.baseline])
    if args.auto_extensions:
        command.append("--auto-extensions")
    local = bool(args.php_src) and not (args.files or args.virtual or args.embedded)
    try:
        bin_dir = Path(os.environ["PHPC_EMBED_RUNTIME"]) / "bin" if args.baseline == "sdk" else Path()
        version = subprocess.check_output([bin_dir / "php", "-n", "-r", "echo PHP_VERSION;"], text=True)
        config = subprocess.check_output([bin_dir / "php-config", "--version"], text=True).strip()
        if version != config:
            parser.error(f"PHP {version} does not match php-config {config}")
        if args.php_src:
            root = args.php_src.resolve(strict=True)
            pins = reviewed(root)
            names = list(pins)
            if local:
                command.append("--local")
        elif args.controls:
            root = HERE / "controls"
            names = ["wrong.phpt", "redeclare.phpt"]
        else:
            root = HERE / "fixtures"
            names = sorted(p.name for p in root.glob("*.phpt"))
            if len(names) != 25:
                parser.error("expected 25 original tests")
        if args.files:
            command.append("--files")
        child = subprocess.run([*command, "--php-src", root, *names], stdout=subprocess.PIPE)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write(child.stdout)
    if child.returncode not in (0, 1):
        return 2
    try:
        report = json.loads(child.stdout)
        rows = validate(report)
    except ValueError as exc:
        parser.error(str(exc))
    if (report["version"] != version or report["files"] != args.files or report["local"] != local
            or ("embedded" in report["modes"]) != args.embedded
            or report.get("baseline") != args.baseline or report.get("auto_extensions") != args.auto_extensions
            or "runtime" not in report or "verdicts" not in report):
        parser.error("unexpected PHP, execution mode or report format")
    if args.php_src and {name: row["sha256"] for name, row in rows.items()} != pins:
        parser.error("reported inputs differ from the 64 reviewed PHPTs")
    print(version, report["verdicts"], report["modes"], report["pack_diagnostics"], file=sys.stderr)
    if rows.keys() != set(names):
        print("unexpected PHPT selection", file=sys.stderr)
        return 1
    if args.controls:
        return int(child.returncode != 1 or not controls_detected(rows))

    status = child.returncode
    for name, row in rows.items():
        if name == "arrays_find.phpt" and version.startswith("8.3."):
            expected = row["status"] == "SKIP" and row.get("reason") == "skip array_find requires PHP 8.4"
        else:
            expected = row["status"] == "PASS"
        if not expected:
            print(name, row["status"], row.get("reason"), file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())

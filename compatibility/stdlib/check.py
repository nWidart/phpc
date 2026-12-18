"""Run one standard library selection through phpt.py and check its JSON report."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def reviewed(root):
    names = []
    for line in (HERE / "upstream.sha256").read_text().splitlines():
        digest, name = line.split()
        path = root / name
        if (not name.startswith("ext/") or path.suffix != ".phpt"
                or path.resolve(strict=True) != path or not path.is_file()):
            raise ValueError(f"invalid or symlinked test: {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"unreviewed contents: {name}")
        names.append(name)
    if len(names) != 64 or len(set(names)) != 64:
        raise ValueError("expected 64 distinct upstream tests")
    return names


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
    parser.add_argument("--files", action="store_true", help="move a file-backed bundle before execution")
    args = parser.parse_args()
    command = [sys.executable, HERE.parent / "phpt.py", "--timeout", "45", "--json"]
    try:
        version = subprocess.check_output(["php", "-n", "-r", "echo PHP_VERSION;"], text=True)
        config = subprocess.check_output(["php-config", "--version"], text=True).strip()
        if version != config:
            parser.error(f"PHP {version} does not match php-config {config}")
        if args.php_src:
            root = args.php_src.resolve(strict=True)
            names = reviewed(root)
            if not args.files:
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
    report = json.loads(child.stdout)
    print(version, report["summary"], report["modes"], report["pack_diagnostics"], file=sys.stderr)
    rows = {row["test"]: row for row in report["results"]}
    if len(report["results"]) != len(names) or rows.keys() != set(names):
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

"""Check the six reviewed offline fixtures against host PHP or the embedded SDK CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ci"))
from compare import require, validate


# The PHPT declares the direct requirement. Check dependencies in the
# producer's actual registry as well, without requesting them as overrides.
REQUIRED = {
    "mb-dynamic.phpt": {"mbstring"},
    "openssl-digest.phpt": {"openssl"},
    "pdo-sqlite.phpt": {"pdo", "pdo_sqlite"},
    "session-reopen.phpt": {"session"},
    "sqlite-blob.phpt": {"sqlite3"},
    "xml-reader.phpt": {"xmlreader", "dom", "libxml"},
}


def reviewed(root, manifest):
    pins = {}
    for line in manifest.read_text(encoding="ascii").splitlines():
        digest, name = line.split()
        require(name in REQUIRED and name not in pins, f"unexpected or duplicate fixture: {name}")
        path = root / name
        require(path.resolve(strict=True) == path and path.is_file(), f"unsafe fixture: {name}")
        require(hashlib.sha256(path.read_bytes()).hexdigest() == digest, f"unreviewed fixture: {name}")
        pins[name] = digest
    require(pins.keys() == REQUIRED.keys(), "incomplete extension manifest")
    return pins


def check(report, pins, profile):
    rows = validate(report)
    require({name: row["sha256"] for name, row in rows.items()} == pins, "fixture selection changed")
    linked = profile != "host"
    require("runtime" in report and not report["local"] and not report["files"]
            and ("embedded" in report["modes"]) == linked
            and report["baseline"] == ("sdk" if linked else "host")
            and report["auto_extensions"] == (profile == "auto"), "unexpected runtime or mode")
    ok = True
    for name, row in rows.items():
        if row["status"] != "PASS" or row["stock_exit"] != 0:
            print(name, row["verdict"], row.get("reason", "unexpected exit"), file=sys.stderr)
            ok = False
        elif profile == "auto":
            missing = REQUIRED[name].difference(row["selected_extensions"])
            require(not missing, f"{name}: missing linked requirements {sorted(missing)}")
    print(profile, report["version"], report["verdicts"], report["modes"], file=sys.stderr)
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("host", "full", "auto"), default="host")
    parser.add_argument("--phpc", type=Path)
    args = parser.parse_args()
    root = HERE / "fixtures"
    try:
        pins = reviewed(root, HERE / "fixtures.sha256")
        cmd = [sys.executable, "-B", HERE.parent / "phpt.py", "--json", "--php-src", root, "--timeout", "45"]
        if args.phpc:
            cmd.extend(["--phpc", args.phpc])
        if args.profile != "host":
            cmd.extend(["--embedded", "--baseline", "sdk"])
        if args.profile == "auto":
            cmd.append("--auto-extensions")
        child = subprocess.run([*cmd, *pins], stdout=subprocess.PIPE)
        if child.returncode not in (0, 1):
            return 2
        ok = check(json.loads(child.stdout), pins, args.profile)
        sys.stdout.buffer.write(child.stdout)
        return int(not ok or child.returncode != 0)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())

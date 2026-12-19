"""Compare stock SDK PHP and two relocated Doctrine DBAL executables offline."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
POLICY = HERE / "policy.json"
ROWS = [(10, None, 1), (20, "Mia", 3), (30, "O'Neil", 2)]
EXPECTED = (b"pending 6\n"
            b"Doctrine\\DBAL\\Exception\\UniqueConstraintViolationException 23000\n"
            + json.dumps(ROWS, separators=(",", ":")).encode() + b"\n")
MODES = {"default": [], "auto": ["--auto-extensions"]}
REQUIRED_MODULES = {
    "main.php",
    "vendor/autoload.php",
    "vendor/doctrine/dbal/src/Driver/PDO/SQLite/Driver.php",
    "vendor/doctrine/dbal/src/Exception/UniqueConstraintViolationException.php",
}


def compare(label, expected, actual):
    if actual != expected:
        raise ValueError(f"{label}: expected {expected!r}, got {actual!r}")


def pins(path):
    packages = json.loads(path.read_bytes())["packages"]
    return {p["name"]: (p["version"], p["dist"]["reference"]) for p in packages}


def compile_apps(phpc, sdk, build, moved, packages):
    env = {"PHPC_EMBED_RUNTIME": str(sdk), "PATH": f"{sdk}/bin:{os.environ['PATH']}",
           "HOME": str(build), "TMPDIR": str(build)}

    def compiler(*args):
        result = subprocess.run([phpc, *args], cwd=build, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, timeout=300, check=True)
        return result.stdout.decode()

    app = build / "app"
    entry = app / "main.php"
    discovery = json.loads(compiler("discover", entry))
    compare("discovered packages", sorted(packages), discovery["packages"])
    compare("discovery warnings", [], discovery["warnings"])
    audit = json.loads(compiler("audit", "--policy", POLICY, entry))
    plan = audit["plan"]
    compare("blocked files", {}, plan["blocked"])
    compare("excluded files", json.loads(POLICY.read_bytes())["exclude"], plan["excluded"])
    modules = {str(path.relative_to(app)) for path in app.rglob("*.php")}
    compare("undiscovered PHP files", [], sorted(modules - set(discovery["files"])))
    compare("missing PHP modules", [], sorted(modules - set(plan["modules"])))
    print(f"Discovered {len(packages)} packages, {len(modules)} modules, "
          f"{len(plan['resources'])} resources")

    for mode, flags in MODES.items():
        binary = build / mode
        log = compiler("standalone", "--embedded", *flags, "--composer", "--policy",
                       POLICY, entry, binary)
        if mode == "auto":
            prefix = "Selected PHP extensions: "
            extensions = next((line[len(prefix):].split(", ") for line in log.splitlines()
                               if line.startswith(prefix)), [])
            if not {"pdo", "pdo_sqlite"}.issubset(extensions):
                raise ValueError(f"Missing PDO SQLite in automatic selection: {log}")
            print(prefix + ", ".join(extensions))
        binary.rename(moved / mode)


def check_probe(files, trace):
    modules = {name.removeprefix("/__phpc__/") for name in json.loads(files)}
    compare("missing runtime modules", [], sorted(REQUIRED_MODULES - modules))
    compare("VM trace", sorted(f"phpc_vm {name}" for name in modules),
            sorted(trace.decode().splitlines()))
    print(f"Checked {len(modules)} VM modules without readable source")


def exercise(command, state, expected, probe=False):
    state.mkdir()
    database = state / "seats.sqlite"
    env = {"PATH": "", "HOME": str(state), "TMPDIR": str(state)}
    args = [*command, database]
    if probe:
        env["PHPC_VM_TRACE"] = "1"
        args.append("--probe")
    result = subprocess.run(args, cwd=state, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=60)
    if result.returncode:
        raise ValueError(f"{state.name} exited {result.returncode}: {result.stdout!r} {result.stderr!r}")
    if probe:
        compare(f"{state.name} stdout", expected, result.stdout[:len(expected)])
        check_probe(result.stdout[len(expected):], result.stderr)
    else:
        compare(f"{state.name} stdout", expected, result.stdout)
        compare(f"{state.name} stderr", b"", result.stderr)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        rows = connection.execute("SELECT seat, guest, tickets FROM seats ORDER BY seat").fetchall()
    compare(f"{state.name} persisted rows", ROWS, rows)
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vendor", type=Path, help="trusted vendor directory from the locked install")
    parser.add_argument("--phpc", type=Path, default=HERE.parents[2] / "target/release/phpc")
    args = parser.parse_args()
    if not os.environ.get("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to an embedded SDK installation")
    sdk = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve(strict=True)
    packages = pins(HERE / "composer.lock")
    compare("installed packages", packages, pins(args.vendor / "composer/installed.json"))

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        moved = root / "moved"
        moved.mkdir()
        with tempfile.TemporaryDirectory(dir=root) as scratch:
            build = Path(scratch)
            app = build / "app"
            shutil.copytree(args.vendor, app / "vendor", symlinks=True)
            for name in ("main.php", "composer.json"):
                shutil.copyfile(HERE / name, app / name)
            stock = exercise([sdk / "bin/php", "-n", app / "main.php"], root / "stock", EXPECTED)
            compile_apps(args.phpc.resolve(strict=True), sdk, build, moved, packages)

        # The staged application, vendor tree and compiler scratch space are gone.
        for mode in MODES:
            exercise([moved / mode], root / mode, stock)
            exercise([moved / mode], root / f"{mode}-probe", stock, probe=True)
            print(f"PASS {mode}: stock output and persisted rows match")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL Doctrine: {error}")

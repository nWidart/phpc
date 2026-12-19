"""Run the offline compatibility gate for one PHP minor on PATH."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from compare import hazards, require, validate


HERE = Path(__file__).resolve().parent
COMPAT = HERE.parent
ROOT = COMPAT.parent
CONTROLS = {
    "controls/wrong.phpt": (None, None, "stock EXPECT mismatch, expected b'yes', got b'no'"),
    # Only the driver's temporary work directory varies in this refusal.
    "controls/payload.phpt": (0, None, re.compile(
        re.escape("vm pack exit 1, stdout b'', stderr b'phpc: cannot pack __halt_compiler() payload in ")
        + r"/[^'|]*/phpt-[a-z0-9_]{8}/work/controls/payload\.php"
        + re.escape(": unproven `substr` on line 1 may read it, source-free builds omit the payload\\n'"))),
    "ci/controls/compile-error.phpt": (255, "MATCH", "vm pack exit 255,"),
}
# Literal output before the halt cannot read the payload that VM bundles omit.
SAFE_PAYLOAD = "controls/payload-safe.phpt"
PATH_CASES = ["exception-file.phpt", "reflection-file.phpt", "source-read.phpt"]
INCLUDE_CASES = ["late-include.phpt", "unused-include.phpt"]
SUITES = {
    "relocatable": [],
    "local": ["--local"],
    "moved": ["--files"],
    "files": ["--files", "--php-src", COMPAT / "files", "relocation.phpt", "server-gpc.phpt", *PATH_CASES],
    "local-paths": ["--local", "--php-src", COMPAT / "files", *PATH_CASES],
    "includes": ["--files", "--runtime-includes", "--php-src", COMPAT / "files", *INCLUDE_CASES],
    "local-includes": ["--local", "--runtime-includes", "--php-src", COMPAT / "files", *INCLUDE_CASES],
    "controls": ["--php-src", COMPAT, *CONTROLS],
    "safe-payload": ["--php-src", COMPAT, SAFE_PAYLOAD],
}
SELECTIONS = {
    "stdlib": ["stdlib/check.py"],
    "stdlib-moved": ["stdlib/check.py", "--files"],
    "stdlib-controls": ["stdlib/check.py", "--controls"],
    "extension-cases": ["extensions/check.py"],
}


def probe(*args):
    return subprocess.check_output(args, timeout=15, text=True).strip()


def preflight(minor):
    config = shutil.which("php-config")
    require(config, "php-config missing from PATH")
    runtime = json.loads(probe("php", "-n", "-d", "zend_extension=opcache", "-r", """
        if (!extension_loaded('tokenizer') || !extension_loaded('Zend OPcache')) exit(1);
        echo json_encode(['php' => PHP_BINARY, 'version' => PHP_VERSION,
            'php_sha256' => hash_file('sha256', PHP_BINARY),
            'opcache_sha256' => hash_file('sha256', ini_get('extension_dir').'/opcache.so')]);
    """))
    version = runtime["version"]
    require(version.startswith(minor + "."), f"expected PHP {minor}, found {version}")
    require(probe(config, "--version") == version
            and Path(probe(config, "--php-binary")).samefile(runtime["php"]),
            f"php-config {config} does not match {runtime['php']} {version}")
    require(runtime["php_sha256"] and runtime["opcache_sha256"], "cannot fingerprint runtime")
    return dict(runtime, php_config=str(Path(config).resolve()), system=platform.system(),
                machine=platform.machine())


def check_suite(suite, cases, minor):
    if suite == "controls":
        expected = set(CONTROLS)
    elif suite == "safe-payload":
        expected = {SAFE_PAYLOAD}
    elif suite == "files":
        expected = {"relocation.phpt", "server-gpc.phpt", *PATH_CASES}
    elif suite == "local-paths":
        expected = set(PATH_CASES)
    elif suite in ("includes", "local-includes"):
        expected = set(INCLUDE_CASES)
    else:
        expected = set((HERE / "fixtures.txt").read_text().splitlines())
    problems = []
    for name in sorted(expected | cases.keys()):
        row = cases.get(name, {})
        if not row:
            kind = "dropped"
        elif name not in expected:
            kind = "unreviewed"
        elif suite == "controls":
            code, diagnostic, reason = CONTROLS[name]
            if (row["status"] == "FAIL" and row.get("stock_exit") == code
                    and row.get("pack_diagnostic") == diagnostic
                    and row.get("run") == ("PASS" if code is not None else None)
                    and not list(hazards(row))
                    and (reason.fullmatch(row["reason"]) if isinstance(reason, re.Pattern)
                         else row["reason"].startswith(reason) if diagnostic
                         else row["reason"] == reason)):
                continue
            kind = "unexpected_control"
        elif minor == "8.3" and name == "property-hooks.phpt":
            if row["status"] == "SKIP" and row["reason"] == "skip requires PHP 8.4":
                continue
            kind = "unexpected_hook_result"
        elif row["status"] != "PASS":
            kind = row["status"].lower()
        elif row["stock_exit"] != {"diagnostics.phpt": 255, "memory-limit.phpt": 255,
                                  "shutdown.phpt": 17, "unused-include.phpt": 19}.get(name, 0):
            kind = "stock_exit"
        else:
            continue
        problems.append(dict(test=name, kind=kind, hazards=list(hazards(row)) if row else [],
                             actual=row))
    return problems


def run_suite(suite, args, environment, output):
    proc = subprocess.run([sys.executable, COMPAT / "phpt.py", "--json", "--jobs", str(args.jobs),
                           "--timeout", "30", *SUITES[suite]], stdout=subprocess.PIPE)
    report = json.loads(proc.stdout)
    cases = validate(report)
    require(proc.returncode == int(bool(report["summary"]["FAIL"] or not report["summary"]["PASS"])),
            f"unexpected driver exit {proc.returncode}")
    require(all(report[key] == environment[key] for key in ("version", "php"))
            and report["local"] == ("--local" in SUITES[suite])
            and report["files"] == ("--files" in SUITES[suite])
            and report.get("runtime_includes", False) == ("--runtime-includes" in SUITES[suite])
            and not report["allow_unlimited_memory"] and report["timeout"] == 30
            and report["jobs"] == args.jobs, "unexpected driver environment")
    report["environment"] = environment
    output.write_text(json.dumps(report, indent=2) + "\n")
    problems = check_suite(suite, cases, args.minor)
    return dict(summary=report["summary"], verdicts=report["verdicts"], modes=report["modes"],
                pack_diagnostics=report["pack_diagnostics"], phpc_sha256=report["phpc_sha256"],
                regressions=problems)


def run_selection(name, environment, compiler_hash, output):
    # The helper's exit code describes its policy. JSON retains the raw PHPT run.
    script, *flags = SELECTIONS[name]
    proc = subprocess.run([sys.executable, COMPAT / script, *flags],
                          stdout=subprocess.PIPE)
    if proc.returncode not in (0, 1):
        proc.check_returncode()
    report = json.loads(proc.stdout)
    validate(report)
    require(all(report[key] == environment[key] for key in ("version", "php"))
            and report["phpc_sha256"] == compiler_hash and not report["local"]
            and report["files"] == ("--files" in flags),
            f"{name} used a different PHP or compiler or bundle mode")
    report["environment"] = environment
    output.write_text(json.dumps(report, indent=2) + "\n")
    return proc.returncode == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("minor", choices=("8.3", "8.4"))
    parser.add_argument("--jobs", type=int, default=1, choices=(1, 2))
    args = parser.parse_args()
    os.chdir(ROOT)
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", CARGO_TARGET_DIR=str(ROOT / "target"))
    output = ROOT / "target/compatibility" / args.minor
    output.mkdir(exist_ok=True, parents=True)
    for name in (*SUITES, *SELECTIONS, "gate"):
        (output / f"{name}.json").unlink(missing_ok=True)

    result = dict(status="ok", minor=args.minor, suites={}, checks={})
    try:
        environment = result["environment"] = preflight(args.minor)
        subprocess.run(["cargo", "build", "--release", "--offline", "--locked", "--jobs", "2"],
                       check=True)
        for test in (COMPAT / "test_phpt.py", HERE / "test_ci.py", COMPAT / "runtime/test_audit.py",
                     COMPAT / "runtime/test_probe.py", COMPAT / "applications/test_runner.py",
                     COMPAT / "profiles/test_profiles.py", COMPAT / "extensions/test_check.py"):
            subprocess.run([sys.executable, test], check=True)
        for suite in SUITES:
            print(f"PHP {args.minor} {suite}", flush=True)
            data = run_suite(suite, args, environment, output / f"{suite}.json")
            result["suites"][suite] = data
            require(data["phpc_sha256"] == result["suites"]["relocatable"]["phpc_sha256"],
                    "compiler changed between suites")
            print(data["summary"], flush=True)
            if data["regressions"]:
                result["status"] = "regression"
                print(json.dumps(data["regressions"], indent=2), file=sys.stderr)
        compiler_hash = result["suites"]["relocatable"]["phpc_sha256"]
        for name in SELECTIONS:
            ok = run_selection(name, environment, compiler_hash, output / f"{name}.json")
            result["checks"][name] = "ok" if ok else "regression"
        checks = {
            "applications": [sys.executable, COMPAT / "applications/run.py"],
            "extensions": ["cargo", "test", "--offline", "--locked", "--release", "--jobs", "2",
                           "--test", "extensions", "--", "--test-threads=1", "--nocapture"],
            "bundles": ["cargo", "test", "--offline", "--locked", "--release", "--jobs", "2",
                        "--test", "vm", "--test", "standalone", "--", "--test-threads=1"],
        }
        for name, command in checks.items():
            ok = subprocess.run(command).returncode == 0
            result["checks"][name] = "ok" if ok else "regression"
        if "regression" in result["checks"].values():
            result["status"] = "regression"
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result.update(status="error", error=str(exc))
        print(exc, file=sys.stderr)
    path = output / "gate.json"
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['status']}: {path}")
    return {"ok": 0, "regression": 1, "error": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())

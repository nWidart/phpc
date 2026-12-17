"""Compare cached macOS framework startup across three trusted executable directories."""
import argparse
import base64
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from frameworks import CASES, ENTRIES, EXPECTED, PHP, SETUP, TRACES, run

VARIANTS = ("baseline", "updated", "vm")
SANDBOX = ["/usr/bin/sandbox-exec", "-p",
           '(version 1)(allow default)(deny file-read* (subpath "/opt/homebrew") (subpath "/usr/local"))']
SYMFONY = "vendor/symfony/console/Application.php"
LARAVEL = "vendor/laravel/framework/src/Illuminate/Foundation/Application.php"


def environment(root, key, path=""):
    cache = root / "cache"
    cache.mkdir(mode=0o700, parents=True)
    return dict(PATH=path, APP_KEY=key, TMPDIR=str(cache), PHPC_STATE_DIR=str(root / "state"))


def stock_outputs(key):
    outputs = {}
    with tempfile.TemporaryDirectory() as source:
        root = Path(source).resolve()
        apps = root / "apps"
        env = environment(root, key, os.environ["PATH"])
        subprocess.run([SETUP, apps], stdout=subprocess.DEVNULL, check=True)
        for case, name in CASES.items():
            cmd = PHP + [apps / ENTRIES[name], case]
            _, out = run(cmd, root, env, EXPECTED.get(case))
            if case == "list" and (b"Laravel Framework" not in out or b"Available commands:" not in out):
                raise ValueError("unexpected Artisan list")
            outputs[case] = out
    return outputs


def prove_vm(cmd, cwd, env, expected, proof):
    proc = subprocess.run(cmd, cwd=cwd, env=dict(env, PHPC_VM_TRACE="1"),
                          capture_output=True, timeout=120)
    if proc.returncode or proc.stdout != expected:
        raise ValueError(f"{cmd[0]} exit {proc.returncode}: {proc.stdout[:200]!r} {proc.stderr[:500]!r}")
    required = SYMFONY if cmd[-1] == "quote" else LARAVEL
    lines = proc.stderr.splitlines(keepends=True)
    hits = lines.count(f"phpc_vm {required}\n".encode())
    proof.update(required=required, hits=hits, total=len(lines))
    for line in lines:
        if not re.fullmatch(rb"phpc_vm [^\s]+\n", line):
            raise ValueError(f"unexpected VM trace: {line[:300]!r}")
    if not hits:
        raise ValueError(f"missing VM trace for {required}")


def round_order(index):
    # Rotate the middle slot as well as reversing each consecutive pair.
    offset = (index // 2) % len(VARIANTS)
    order = VARIANTS[offset:] + VARIANTS[:offset]
    return order[::-1] if index % 2 else order


def bench(dirs, tmp, report):
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    outputs = stock_outputs(key)
    envs = {v: environment(tmp / v, key) for v in VARIANTS}

    # Keep one private runtime cache per variant. Blade reuses the JSON executable.
    for variant in VARIANTS:
        for case, name in CASES.items():
            cmd = [dirs[variant] / name, case]
            try:
                elapsed, _ = run(SANDBOX + cmd, tmp, dict(envs[variant], PHPC_TRACE="1"),
                                 outputs[case], TRACES[case])
            except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                raise ValueError(f"first launch {variant} {case}: {error}") from error
            report["first_sandboxed_ns"][variant][case] = elapsed

    for case, name in CASES.items():
        proof = report["vm_proof"][case] = {}
        try:
            prove_vm([dirs["vm"] / name, case], tmp, envs["vm"], outputs[case], proof)
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            report["failures"].append(f"vm proof {case}: {error}")
    if report["failures"]:
        return

    report["load_start"] = os.getloadavg()
    for index in range(report["rounds"]):
        order = round_order(index)
        report["order"].append(order)
        for variant in order:
            for case, name in CASES.items():
                cmd = [dirs[variant] / name, case]
                try:
                    elapsed, _ = run(cmd, tmp, envs[variant], outputs[case])
                except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                    report["failures"].append(f"round {index + 1} {variant} {case}: {error}")
                    continue
                report["samples_ns"][variant][case].append(elapsed)
    report["load_end"] = os.getloadavg()
    # Instrumented launches stay outside the main wall-clock comparison.
    for index in range(report["phase_rounds"]):
        for variant in round_order(index):
            if variant == "baseline":
                continue
            proc = subprocess.run([dirs[variant] / "http", "json"], cwd=tmp,
                                  env=dict(envs[variant], PHPC_STARTUP_TRACE="1"),
                                  capture_output=True, timeout=120)
            match = re.fullmatch(rb"phpc_startup runtime_us=(\d+) application_us=(\d+) child_us=(\d+)\n",
                                 proc.stderr)
            if proc.returncode or proc.stdout != outputs["json"] or not match:
                raise ValueError(f"{variant} JSON phase trace failed: {proc.stderr[:300]!r}")
            for phase, value in zip(("runtime", "application", "child"), match.groups()):
                report["json_phases_us"][variant][phase].append(int(value))
    for variant, row in report["samples_ns"].items():
        for case, samples in row.items():
            if len(samples) == report["rounds"]:
                report["stats_ns"][variant][case] = dict(
                    p50=statistics.median(samples),
                    p95=sorted(samples)[math.ceil(len(samples) * .95) - 1],
                    max=max(samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for variant in VARIANTS:
        parser.add_argument(variant, type=Path, help="directory containing console, artisan and http")
    parser.add_argument("--rounds", default=20, type=int)
    parser.add_argument("--phase-rounds", default=0, type=int,
                        help="additional JSON launches with launcher phase timing on updated and VM builds")
    args = parser.parse_args()
    if args.rounds < 1 or args.phase_rounds < 0:
        parser.error("positive round count required")
    dirs = {v: getattr(args, v).resolve() for v in VARIANTS}
    for directory in dirs.values():
        for name in ENTRIES:
            path = directory / name
            if not path.is_file() or not os.access(path, os.X_OK):
                parser.error(f"expected executable: {path}")

    report = dict(rounds=args.rounds, logical_cpus=os.cpu_count(), load_before=os.getloadavg(),
                  directories={v: str(d) for v, d in dirs.items()}, order=[],
                  first_sandboxed_ns={v: {} for v in VARIANTS},
                  phase_rounds=args.phase_rounds,
                  json_phases_us={v: dict(runtime=[], application=[], child=[]) for v in ("updated", "vm")},
                  vm_proof={}, failures=[], failed=True,
                  samples_ns={v: {case: [] for case in CASES} for v in VARIANTS},
                  stats_ns={v: {} for v in VARIANTS})
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(dirs, Path(tmp).resolve(), report)
        report["failed"] = bool(report["failures"])
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        report["failures"].append(str(error))
    finally:
        print(json.dumps(report, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())

"""Measure one operation in a fresh process with an empty application state."""
import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import sys
import tempfile

import dispatch_apps as apps
from process_rss import run_once

HEADROOM = {"laravel": 4096, "symfony": 512, "monolog": 128, "psr7": 128}  # KiB
VARIANTS = ("stock", "compressed", "uniform", "static", "trained")
CASES = tuple(apps.EXPECTED)
BUDGET = re.compile(rb"Module budget: selected (\d+) of (\d+) candidates, executable (\d+) of (\d+) bytes")


def order(index):
    # A balanced Latin square and its reverse for an odd number of variants.
    row = [VARIANTS[(index + offset) % 5] for offset in (0, 1, -1, 2, -2)]
    return row if index % 10 < 5 else row[::-1]


def application(case):
    return "laravel" if case in ("json", "blade") else case


def sample(root, php, variant, case, secret, trace=False):
    app = application(case)
    if variant == "stock":
        cmd = [php, "-n", root / "stock" / app / apps.ENTRIES[app]]
    else:
        cmd = [root / variant / app]
    if app == "laravel":
        cmd.append(case)
    with tempfile.TemporaryDirectory(dir=root) as state:
        env = dict(PATH="", LINES="24", COLUMNS="80", APP_KEY=secret,
                   PHPC_STATE_DIR=state, TMPDIR=state)
        if trace:
            env.update(PHPC_TRACE="1", PHPC_VM_TRACE="1")
        out, err, ns, rss = run_once(cmd, cwd=state, env=env)
        if out != apps.EXPECTED[case] or min(ns, rss) <= 0:
            raise ValueError(f"{variant} {case}: invalid measurement or output {out[:120]!r}")
        apps.validate(err, app, case, 0, trace)
        if case == "blade" and variant != "stock" and any(
                (Path(state) / "storage/framework/views").rglob("*")):
            raise ValueError(f"{variant}: runtime Blade compilation")
        return err if trace else [ns, rss]


def prepare(root, compiler, frameworks, php, secret):
    env = {"PATH": os.environ["PATH"], "PHPC_EMBED_RUNTIME": str(php.parent.parent)}
    stock = root / "stock"
    report = {"locks": apps.fixtures(frameworks, stock), "builds": {}}
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        src = work / "projects"
        shutil.copytree(stock, src, symlinks=True)
        laravel = src / "laravel"
        audit = work / "audit.json"
        audit.write_bytes(apps.run([compiler, "audit", "--policy", apps.TEMPLATES / "http.json",
                                   laravel / "request.php"], env=env).stdout)
        generated = work / "generated"
        apps.run([php, "-n", apps.TEMPLATES / "prepare.php", laravel, audit,
                  apps.TEMPLATES / "blade.php", generated],
                 env=dict(env, APP_KEY=secret, PHPC_STATE_DIR=str(work / "prepare")))
        for name, kib in HEADROOM.items():
            entry = src / name / apps.ENTRIES[name]
            policy = []
            if name == "laravel":
                policy = ["--policy", generated / "policy.json"]
            elif name != "symfony":
                policy = ["--policy", apps.HERE / "policy.json"]
            inventory = json.loads(apps.run([compiler, "audit", *policy, entry], env=env).stdout)
            modules = inventory["plan"]["modules"]
            uniform, trained = work / "uniform", work / "trained"
            uniform.write_text("".join(f"phpc_vm {path}\n" for path in modules))
            builds = report["builds"][name] = {}
            cap = kernels = None
            for variant in VARIANTS[1:]:
                flags = [] if cap is None else [f"--binary-budget={cap}"]
                if variant in ("uniform", "trained"):
                    flags.append(f"--raw-modules={work / variant}")
                print(f"Building {name} {variant}", file=sys.stderr, flush=True)
                output = work / "program"
                result = apps.run([compiler, "standalone", "--embedded", *flags,
                                   "--composer", *policy, entry, output], env=env)
                mapping = apps.parse_build(result.stdout)
                if kernels is None:
                    kernels = mapping
                if result.stderr or mapping != kernels or not set(apps.NATIVE[name]).issubset(mapping):
                    raise ValueError(f"unexpected build {result.stdout!r} {result.stderr!r}")
                moved = root / variant / name
                moved.parent.mkdir(exist_ok=True)
                output.rename(moved)
                size = moved.stat().st_size
                info = builds[variant] = {"bytes": size, "sha256": apps.digest(moved.read_bytes())}
                if variant == "compressed":
                    cap = size + kib * 1024
                    case = "json" if name == "laravel" else name
                    proof = sample(root, php, variant, case, secret, trace=True)
                    trained.write_bytes(b"".join(line for line in proof.splitlines(True)
                                                if line.startswith(b"phpc_vm ")))
                    continue
                matches = BUDGET.findall(result.stdout)
                if len(matches) != 1:
                    raise ValueError(f"invalid budget summary {result.stdout!r}")
                count, candidates, actual, limit = map(int, matches[0])
                if not 0 < count <= candidates or actual != size or limit != cap or size > cap:
                    raise ValueError(f"{name} {variant}: unexpected selection {matches}")
                info.update(selected=count, candidates=candidates, cap=cap)
            if builds["uniform"]["candidates"] != builds["static"]["candidates"]:
                raise ValueError(f"{name}: uniform control missed candidates")
    return report


def summarize(rows):
    def stats(values):
        return [statistics.median(values), sorted(values)[math.ceil(.95 * len(values)) - 1],
                max(values)]

    report = {}
    for variant in VARIANTS:
        times = [r[variant][0] for r in rows]
        peaks = [r[variant][1] for r in rows]
        gains = [1 - row[variant][0] / row["uniform"][0] for row in rows]
        report[variant] = dict(ns=stats(times), rss_bytes=stats(peaks),
                               median_saving_vs_uniform=statistics.median(gains),
                               wins_vs_uniform=sum(g > 0 for g in gains))
    return report


def measure(root, php, secret, rounds):
    proofs = {}
    for case in CASES:
        sample(root, php, "stock", case, secret)
        traces = [sample(root, php, v, case, secret, trace=True) for v in VARIANTS[1:]]
        if len(set(traces)) != 1:
            raise ValueError(f"{case}: VM or native traces differ")
        proofs[case] = dict(sha256=apps.digest(traces[0]), loads=traces[0].count(b"phpc_vm "))
    loads, samples = [], {case: [] for case in CASES}
    started = datetime.now().astimezone().isoformat()
    for i in range(rounds):
        loads.append(os.getloadavg())
        for j in range(len(CASES)):
            case = CASES[(i + j) % len(CASES)]
            variants = order(i + CASES.index(case))
            samples[case].append({v: sample(root, php, v, case, secret) for v in variants})
    loads.append(os.getloadavg())
    return dict(started=started, finished=datetime.now().astimezone().isoformat(),
                load=loads, rounds=rounds, proofs=proofs, samples_ns_rss_bytes=samples,
                summary={case: summarize(rows) for case, rows in samples.items()})


def metadata(compiler, php):
    return dict(platform=platform.platform(), cpu_count=os.cpu_count(),
                php=apps.run([php, "-n", "-v"]).stdout.decode().splitlines()[0],
                compiler_sha256=apps.digest(compiler.read_bytes()),
                php_sha256=apps.digest(php.read_bytes()),
                runtime_sha256=apps.digest((php.parent.parent / "libphpc.a").read_bytes()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("frameworks", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()
    if args.rounds <= 0 or args.rounds % 10:
        parser.error("rounds must be a positive multiple of ten")
    compiler = args.compiler.resolve()
    php = args.sdk.resolve() / "bin/php"
    report = metadata(compiler, php)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        secret = apps.key()
        report.update(prepare(root, compiler, args.frameworks.resolve(), php, secret))
        report.update(measure(root, php, secret, args.rounds))
    print(json.dumps(report))


if __name__ == "__main__":
    main()

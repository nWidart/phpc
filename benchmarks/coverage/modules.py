"""Compare embedded Composer executables, including process startup and shutdown.

Set PHPC_EMBED_RUNTIME and run modules.py --reference OLD --phpc NEW --rounds 20.
Set PHPC_MODULE_PROFILE=1 for a separate candidate/raw/selected pass of the same length.
First launch means first execution of that file, without flushing host caches.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from time import perf_counter_ns

from measure import APPS, HERE, TRACE, check_clean, run
from timings import stats

ENTRIES = ("monolog.php", "php-parser.php", "psr7.php")
VARIANTS = ("reference", "candidate", "raw", "selected")
PROFILE = ("index_ns", "load_ns", "loads", "stored_bytes", "image_bytes", "directories")


def build(root, source, entry, compilers, runtime, oracle):
    executables = {}
    for name in VARIANTS:
        compiler = compilers["reference" if name == "reference" else "candidate"]
        options = ["--raw-modules"] if name == "raw" else []
        if name == "selected":
            # Use a separate training copy. Its launch is never timed.
            train = root / entry / "training"
            shutil.copyfile(executables["candidate"], train)
            train.chmod(0o700)
            _, records = launch(train, oracle, PHPC_VM_TRACE="1")
            train.unlink()
            log = root / entry / "modules.trace"
            log.write_bytes(records)
            options = [f"--raw-modules={log}"]
        output = root / "standalone"
        check_clean(run([compiler, "standalone", "--embedded", *options, "--auto-extensions",
                         "--composer", "--policy", HERE / "policy.json", source / entry, output],
                        PHPC_EMBED_RUNTIME=str(runtime)))
        moved = root / entry / name
        moved.mkdir(mode=0o700, parents=True)
        executables[name] = output.rename(moved / "cli")
    return executables


def launch(path, oracle, *, timed=False, **flags):
    command, cwd, env = [path], path.parent, {"PATH": "", **flags}
    start = perf_counter_ns() if timed else None
    proc = subprocess.run(command, cwd=cwd, env=env, capture_output=True, timeout=60)
    elapsed = perf_counter_ns() - start if timed else None
    if proc.returncode or proc.stdout != oracle or (not flags and proc.stderr):
        raise ValueError(f"{path} {flags}: exit {proc.returncode}, stdout {proc.stdout[:400]!r}, "
                         f"stderr {proc.stderr[-400:]!r}")
    return elapsed, proc.stderr


def trace(path, entry, oracle):
    _, data = launch(path, oracle, PHPC_VM_TRACE="1", PHPC_TRACE="1")
    modules, dispatch = [], Counter()
    for line in data.decode().splitlines(keepends=True):
        if re.fullmatch(r"phpc_vm [^\r\n]+\n", line):
            modules.append(line[8:-1])
        elif line.endswith("\n") and TRACE.fullmatch(line[:-1]):
            dispatch[line[:-1]] += 1
        else:
            raise ValueError(f"{path}: unexpected trace line {line[:200]!r}")
    # Before string predicate lowering, both PHP-Parser helpers stay in Zend.
    # Require identical dispatch (including zero) across all four executables.
    if (entry not in modules or "vendor/autoload.php" not in modules
            or (not dispatch and entry != "php-parser.php")):
        raise ValueError(f"{path}: incomplete VM or dispatch trace")
    return dict(vm_loads=len(modules), modules=modules, dispatch=dispatch)


def profile(paths, oracle, rounds, loads):
    samples = {"candidate": [], "raw": [], "selected": []}
    for i in range(rounds):
        for name in (reversed(samples) if i % 2 else samples):
            _, data = launch(paths[name], oracle, PHPC_MODULE_PROFILE="1")
            match = re.fullmatch(rb"phpc_modules (\{[^\r\n]*\})\n", data)
            row = json.loads(match[1]) if match else {}
            if (row.keys() != set(PROFILE) or row["loads"] != loads
                    or any(type(v) is not int or v < 0 for v in row.values())):
                raise ValueError(f"{paths[name]}: invalid module profile {data[:400]!r}")
            samples[name].append(row)
    for raw, selected, packed in zip(samples["raw"], samples["selected"], samples["candidate"]):
        if not (raw["image_bytes"] == raw["stored_bytes"] == selected["stored_bytes"]
                == selected["image_bytes"] == packed["image_bytes"] > packed["stored_bytes"]
                and min(raw["load_ns"], selected["load_ns"], packed["load_ns"]) > 0):
            raise ValueError(f"unexpected module sizes or timing: {raw}, {selected}, {packed}")
    return {name: {key: stats([row[key] for row in rows]) for key in PROFILE}
            for name, rows in samples.items()}


def order(index, offset):
    # Reverse consecutive pairs and rotate the starting slot every two rounds.
    shift = (offset + index // 2) % len(VARIANTS)
    names = VARIANTS[shift:] + VARIANTS[:shift]
    return names[::-1] if index % 2 else names


def benchmark(entry, paths, oracle, rounds, offset):
    sizes = {name: path.stat().st_size for name, path in paths.items()}
    first = {name: launch(paths[name], oracle, timed=True)[0] for name in order(0, offset)}

    # Check stock output and clean diagnostics again outside the sample set.
    proofs = {}
    for name in VARIANTS:
        path = paths[name]
        launch(path, oracle)
        proofs[name] = trace(path, entry, oracle)
        if proofs[name] != proofs["reference"]:
            raise ValueError(f"{entry}: {name} module order or dispatch differs from reference")

    samples = {name: [] for name in paths}
    schedule = [order(i, offset) for i in range(rounds)]
    before = os.getloadavg()
    for names in schedule:
        for name in names:
            elapsed, _ = launch(paths[name], oracle, timed=True)
            samples[name].append(elapsed)
    after = os.getloadavg()

    comparisons = {}
    for base, trial in (("reference", "candidate"), ("reference", "raw"),
                        ("candidate", "raw"), ("reference", "selected"),
                        ("candidate", "selected"), ("raw", "selected")):
        saved = [a - b for a, b in zip(samples[base], samples[trial])]
        comparisons[f"{trial}_vs_{base}"] = dict(
            saved_bytes=sizes[base] - sizes[trial], paired_saved_ns=stats(saved),
            wins=sum(delta > 0 for delta in saved))
    return dict(stdout=oracle.decode(), trace=proofs["reference"], executable_bytes=sizes,
                first_ns=first, order=schedule, load_before=before, load_after=after,
                wall_ns={name: stats(values) for name, values in samples.items()},
                comparisons=comparisons)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--phpc", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    if not os.getenv("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to the embedded runtime installation")
    if not (APPS / "vendor/autoload.php").is_file():
        parser.error("install the locked dependencies first (apps/README.md)")

    runtime = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve()
    php = runtime / "bin/php"
    compilers = dict(reference=args.reference.resolve(), candidate=args.phpc.resolve())
    report = dict(rounds=args.rounds, cpus=os.cpu_count(),
                  php=check_clean(run([php, "-n", "-r", "echo PHP_VERSION;"])).decode(),
                  compiler_sha256={k: hashlib.sha256(v.read_bytes()).hexdigest()
                                   for k, v in compilers.items()},
                  lock_sha256=hashlib.sha256((APPS / "composer.lock").read_bytes()).hexdigest(),
                  apps={})
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        source = shutil.copytree(APPS, root / "source")
        oracles = {entry: check_clean(run([php, "-n", source / entry])) for entry in ENTRIES}
        paths = {entry: build(root, source, entry, compilers, runtime, oracles[entry]) for entry in ENTRIES}
        shutil.rmtree(source)
        for offset, entry in enumerate(ENTRIES):
            report["apps"][entry] = benchmark(entry, paths[entry], oracles[entry], args.rounds, offset)
        if os.getenv("PHPC_MODULE_PROFILE") == "1":
            for entry, result in report["apps"].items():
                result["profile"] = profile(paths[entry], oracles[entry], args.rounds,
                                            result["trace"]["vm_loads"])
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

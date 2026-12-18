"""Rank instrumented Composer user functions. No production code is changed."""
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter_ns

from measure import (APPS, ENTRIES, HERE, check_clean, checked_output, compile_observer,
                     extensions, observe, packages, run)

# Keep all declarations outside the repeated top-level work. The original
# single execution is the oracle for every repetition.
START = {
    "monolog.php": "$stream = fopen(",
    "php-parser.php": "$actions = publicActions(",
    "psr7.php": "$exports = [",
    "targets.php": "$limits = new RequestLimits(",
}


def repeat(entry, root, count):
    source = (APPS / entry).read_text()
    marker = "\n" + START[entry]
    if source.count(marker) != 1 or "$phpcRound" in source:
        raise ValueError(f"{entry}: fixture boundary changed")
    prefix, work = source.split(marker)
    (root / entry).write_text(
        prefix + f"\nfor ($phpcRound = 0; $phpcRound < {count}; ++$phpcRound) {{"
        + marker + work + "\n}\n")


def timings(data, root, expected):
    rows = {}
    for line in data.decode().splitlines():
        tag, file, number, name, calls, total, own, loop = line.split("\t")
        path = Path(file).relative_to(root)
        key = (path.as_posix(), int(number), name)
        calls, total, own = int(calls), int(total), int(own)
        if (tag != "timing" or ".." in path.parts or not name or int(number) < 1
                or key in rows or calls < 1 or not 0 <= own <= total or loop not in ("0", "1")):
            raise ValueError("invalid or duplicate timing row")
        rows[key] = (calls, total, own, loop == "1")
    if not rows or {k: v[0] for k, v in rows.items()} != expected:
        raise ValueError("timed calls differ from independent coverage observer")
    return rows


def inspect(compiler, file):
    result = run([compiler, "inspect", file], PHPC_INSPECT_SKIPS="1", PHPC_COST_MODEL="1")
    return json.loads(result.stdout) + json.loads(result.stderr)


def classify(plan, line, name):
    # Skip diagnostics can omit namespace and class. Only attribute a bare
    # name on an unambiguous line. Closures have no reliable byte offset.
    if name.endswith("{closure}"):
        return "closure"
    short = name.split("::")[-1].split("\\")[-1]
    matches = [r for r in plan if r["line"] == line and r["function"] in (short, name)]
    if not matches:
        return "unmatched"
    if len(matches) > 1:
        return "ambiguous"
    return matches[0].get("reason", "candidate")


def measure_case(root, entry, oracle, count, timer, rounds):
    wall = {"stock": [], "instrumented": []}
    samples = {}
    for i in range(rounds):
        for mode in (wall if i % 2 == 0 else reversed(wall)):
            modules = [timer] if mode == "instrumented" else []
            start = perf_counter_ns()
            p = run([*extensions(*modules), root / entry])
            elapsed = perf_counter_ns() - start
            wall[mode].append(elapsed)
            diagnostics = checked_output(p, oracle)
            if modules:
                rows = timings(diagnostics, root, count)
                if sum(v[2] for v in rows.values()) > elapsed:
                    raise ValueError("exclusive time exceeds process time")
                for key, (calls, total, own, loop) in rows.items():
                    file, number, name = key
                    row = samples.setdefault(key, dict(file=file, line=number, function=name,
                                                       calls=calls, loop=loop, inclusive_ns=[], self_ns=[]))
                    if row["loop"] != loop:
                        raise ValueError("inconsistent loop evidence")
                    row["inclusive_ns"].append(total)
                    row["self_ns"].append(own)
            else:
                check_clean(p)
    for row in samples.values():
        row["median_self_ns"] = median(row["self_ns"])
    return dict(process_ns=wall, functions=sorted(
        samples.values(), key=lambda row: row["median_self_ns"], reverse=True))


def summarize(rows):
    groups = {}
    for row in rows:
        key = row.get("inspection", "application")
        group = groups.setdefault(key, dict(definitions=0, calls=0, loop_sites=0,
                                             self_ns=[0] * len(row["self_ns"])))
        group["definitions"] += 1
        group["calls"] += row["calls"]
        group["loop_sites"] += int(row["loop"])
        for i, duration in enumerate(row["self_ns"]):
            group["self_ns"][i] += duration
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--repeat", type=int, default=64)
    opt = parser.parse_args()
    if opt.rounds < 2 or opt.rounds % 2 or not 2 <= opt.repeat <= 1000:
        parser.error("use an even positive number of rounds and 2–1000 repetitions")
    lock = APPS / "composer.lock"
    installed = APPS / "vendor/composer/installed.json"
    if not installed.is_file() or packages(lock) != packages(installed):
        parser.error("install the locked dependencies first (apps/README.md)")
    compiler = opt.phpc.resolve()
    report = dict(php=check_clean(run(["php", "-n", "-r", "echo PHP_VERSION;"])).decode(),
                  compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest(),
                  lock_sha256=hashlib.sha256(lock.read_bytes()).hexdigest(),
                  rounds=opt.rounds, repeat=opt.repeat, apps={})
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        timer, observer = base / "timer.so", base / "counter.so"
        compile_observer(timer, HERE / "vendor_time.c")
        compile_observer(observer)
        root = base / "apps"
        root.mkdir()
        shutil.copytree(APPS / "vendor", root / "vendor")
        report["load_before"] = os.getloadavg()
        for entry in ENTRIES:
            oracle = check_clean(run([*extensions(), APPS / entry]))
            repeat(entry, root, opt.repeat)
            results = {}
            for mode, directory, n in [("single", APPS, 1), ("batch", root, opt.repeat)]:
                expected = oracle * n
                counts, extra = observe(extensions(observer), directory, entry, expected)
                if extra or not any(f.startswith("vendor/") for f, _, _ in counts):
                    raise ValueError("missing vendor events or unexpected native trace")
                results[mode] = measure_case(directory, entry, expected, counts, timer, opt.rounds)
            report["apps"][entry] = results
        report["load_after"] = os.getloadavg()
        plans = {}
        for app in report["apps"].values():
            for case in app.values():
                for row in case["functions"]:
                    file = row["file"]
                    if file.startswith("vendor/"):
                        if file not in plans:
                            plans[file] = inspect(compiler, APPS / file)
                        row["inspection"] = classify(plans[file], row["line"], row["function"])
                case["groups"] = summarize(case["functions"])
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

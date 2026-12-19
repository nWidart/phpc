"""Measure parser construction, whole CLI runs and warm PSR-7 indexing."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
APPS = HERE / "apps"
PARSER = Path("vendor/nikic/php-parser/lib/PhpParser/ParserAbstract.php")
CASES = {
    # PHP mode, iterations, warmups, timing boundary
    "cli_construct": ("construct", 1, 0, "wall"),
    "cli_fresh": ("fresh", 1, 0, "wall"),
    "cli_reuse": ("reuse", 1, 0, "wall"),
    "construct": ("construct", 200, 20, "php"),
    "fresh": ("fresh", 2, 1, "php"),
    "reuse": ("reuse", 2, 1, "php"),
}
VARIANTS = ("stock", "sdk", "extension_vm", "extension_native", "embedded_vm", "embedded_native")
PAIRS = (
    ("stock", "sdk"), ("sdk", "embedded_vm"),
    ("stock", "extension_native"), ("extension_vm", "extension_native"),
    ("embedded_vm", "embedded_native"), ("stock", "embedded_native"),
)
# File ordinal, public method name and line, in traversal order on PSR-7 3.7.0.
INDEX = "d33d2ca9fb0ff01f975172fb398bcbea4d0e1c09f0d15e84d546f64a75a531dd"


def run(cmd, **kwargs):
    result = subprocess.run(cmd, capture_output=True, timeout=180, **kwargs)
    if result.returncode:
        raise RuntimeError(f"{cmd} exited {result.returncode}: {result.stderr!r} {result.stdout!r}")
    return result


def build(root, compiler, sdk_php):
    entry = (HERE / "parser_index.php").read_text()
    commands, plans = {}, {}
    for variant, suffix in (("vm", ".inc"), ("native", ".php")):
        app = root / variant
        app.mkdir()
        for file in ("composer.json", "composer.lock"):
            shutil.copyfile(APPS / file, app / file)
        shutil.copytree(APPS / "vendor", app / "vendor")
        # Composer packages stay in Zend on main. Stage the identical class
        # as an application module. Only the .php suffix enters native selection.
        name = "ParserAbstract" + suffix
        shutil.copyfile(app / PARSER, app / name)
        main = app / "main.php"
        main.write_text(entry.replace("ParserAbstract.php", name))
        if variant == "vm":
            commands["stock"] = ["php", "-n", str(main)]
            commands["sdk"] = [str(sdk_php), "-n", str(main)]
        for kind in ("extension", "embedded"):
            label = kind + "_" + variant
            output = root / label
            args = ["build", "--composer"] if kind == "extension" else [
                "standalone", "--embedded", "--composer", "--policy", HERE / "policy.json"]
            plan = run([compiler, *args, main, output])
            summary = plan.stdout.decode()
            count = int(variant == "native")
            if (plan.stderr or f", {count} native functions" not in summary
                    or summary.count("phpc_native_0 PhpParser\\ParserAbstract::createTokenMap ") != count):
                raise RuntimeError(f"Unexpected {label} build: {summary} {plan.stderr!r}")
            plans[label] = summary.replace(str(root), "<work>").splitlines()
            if kind == "extension":
                commands[label] = ["php", "-n", "-d", f"extension={output}/native.so",
                                   str(output / "app/main.php")]
            else:
                moved = root / ("moved " + label)
                output.rename(moved)
                commands[label] = [str(moved)]
    return commands, plans


def sample(cmd, label, case, data, files, trace=False):
    mode, iterations, warmup, timer = CASES[case]
    env = {"PATH": ""} if label.startswith("embedded") else {"PATH": os.environ["PATH"]}
    if trace:
        env["PHPC_TRACE"] = "1"
    if mode == "construct":
        data = b""
    args = [*cmd, mode, str(iterations), str(warmup)]
    start = time.perf_counter_ns()
    proc = run(args, env=env, input=data)
    wall_ns = time.perf_counter_ns() - start
    calls = {"construct": iterations + warmup, "fresh": files * (iterations + warmup),
             "reuse": 1}[mode]
    expected = calls if trace and label.endswith("_native") else 0
    if proc.stderr != b"phpc_native_0 native\n" * expected:
        raise RuntimeError(f"{label} {case} expected {expected} native traces: {proc.stderr[:300]!r}")
    result = json.loads(proc.stdout)
    elapsed = result.pop("ns")
    if type(elapsed) is not int or elapsed < 1:
        raise ValueError(f"{label} {case} invalid duration")
    expected_shape = (0, 175) if mode == "construct" else (files, 331)
    if (result["files"], result["count"]) != expected_shape or (
        mode != "construct" and result["checksum"] != INDEX
    ):
        raise ValueError(f"{label} {case} invalid output {result}")
    value = wall_ns if timer == "wall" else elapsed / iterations
    return result, value


def stats(values):
    return {"p50": statistics.median(values), "p95": sorted(values)[math.ceil(.95 * len(values)) - 1],
            "max": max(values)}


def summarize(samples, variants=VARIANTS, pairs_to_compare=PAIRS):
    summary = {}
    for case, rows in samples.items():
        pairs = {}
        for base, head in pairs_to_compare:
            changes = [100 * (r[head] / r[base] - 1) for r in rows]
            pairs[head + "_vs_" + base] = {
                "median_percent": statistics.median(changes), "wins": sum(n < 0 for n in changes)}
        summary[case] = {"ns": {v: stats([r[v] for r in rows]) for v in variants}, "paired": pairs}
    return summary


def schedule(names, index):
    # Williams design for six treatments. Every treatment occupies each
    # position once and follows every other treatment once per six rounds.
    if len(names) != 6:
        raise ValueError("the schedule requires six treatments")
    return [names[(index + offset) % 6] for offset in (0, 1, -1, 2, -2, 3)]


def measure(commands, data, files, rounds, variants=VARIANTS, pairs=PAIRS):
    expected = {}
    samples = {case: [] for case in CASES}

    def checked(label, case, trace):
        result, duration = sample(commands[label], label, case, data, files, trace)
        key = "map" if CASES[case][0] == "construct" else "index"
        if result != expected.setdefault(key, result):
            raise RuntimeError(f"Wrong {label} {case} result: {result}")
        return duration

    for case in CASES:
        for label in variants:
            checked(label, case, True)
    loads = []
    for i in range(rounds):
        loads.append(os.getloadavg())
        for case in schedule(list(CASES), i):
            order = schedule(variants, i + list(CASES).index(case) + i // 6)
            samples[case].append({label: checked(label, case, False) for label in order})
    loads.append(os.getloadavg())
    return {"expected": expected, "load": loads, "samples_ns": samples, "summary": summarize(samples, variants, pairs)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=HERE.parents[1] / "target/release/phpc")
    parser.add_argument("--rounds", type=int, default=24)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds must be positive")
    if not os.environ.get("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to the matching PHP SDK")
    sdk_php = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve() / "bin/php"
    src = APPS / "vendor/guzzlehttp/psr7/src"
    corpus = [file.read_text() for file in sorted(src.rglob("*.php"))]
    if len(corpus) != 46:
        parser.error("install the locked dependencies in benchmarks/coverage/apps first")
    data = json.dumps(corpus, separators=(",", ":")).encode()
    report = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
              "sdk": run([sdk_php, "-n", "-v"]).stdout.decode().splitlines()[0],
              "system": platform.platform(), "cpus": os.cpu_count(), "rounds": args.rounds,
              "php": run(["php", "-n", "-v"]).stdout.decode().splitlines()[0],
              "corpus_sha256": hashlib.sha256(data).hexdigest(),
              "compiler_sha256": hashlib.sha256(args.compiler.read_bytes()).hexdigest()}
    with tempfile.TemporaryDirectory() as tmp:
        commands, report["plans"] = build(Path(tmp), args.compiler.resolve(), sdk_php)
        report.update(measure(commands, data, len(corpus), args.rounds))
    report["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

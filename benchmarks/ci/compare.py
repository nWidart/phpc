"""Compare two phpc compilers with this checkout's benchmark harnesses.

Each side is a source checkout (built with `cargo build --release --locked`) or
a prebuilt phpc executable. Harness runs alternate between base and head.
Writes base.json, head.json, raw/*.json and summary.md to --out. Exits nonzero
only when a head run fails; base failures are reported and leave head-only rows.
"""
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
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
SIDES = ("base", "head")
MARKER = "<!-- phpc-benchmark-comparison -->"
NOISE = 0.05  # Minimum relative change reported as significant.
COMMENT_LIMIT = 60000  # GitHub caps comment bodies at 65,536 characters.


def compiler(spec, side, bin_dir):
    path = Path(spec).resolve(strict=True)
    if path.is_file():
        return path, path.name
    cmd = ["cargo", "build", "--release", "--locked", "--message-format=json-render-diagnostics"]
    shared = os.environ.get("CARGO_TARGET_DIR")
    if shared:
        # Cargo leaves the checkout path out of a workspace member's fingerprint,
        # so a shared target directory would hand head the base binary. Give each
        # side its own directory.
        cmd += ["--target-dir", str(Path(shared) / side)]
    build = subprocess.run(cmd, cwd=path, stdout=subprocess.PIPE, check=True)
    exe = next(Path(item["executable"]) for item in map(json.loads, build.stdout.splitlines())
               if item.get("executable") and item["target"]["name"] == "phpc")
    # Copy out of the target directory, which the next build may overwrite.
    copy = bin_dir / side / "phpc"
    copy.parent.mkdir(parents=True)
    shutil.copy2(exe, copy)
    rev = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=path,
                         capture_output=True, text=True)
    return copy, rev.stdout.strip() or str(path)


def harness(script, args, phpc, raw):
    """Run one harness invocation and return (report, error)."""
    env = dict(os.environ, PHPC_BINARY=str(phpc))
    env.pop("PHPC_TRACE", None)
    proc = subprocess.run([sys.executable, "-B", ROOT / script, *map(str, args)], cwd=ROOT, env=env,
                          stdout=subprocess.PIPE, text=True)
    raw.write_text(proc.stdout)
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        return {}, f"{script} exited {proc.returncode} without JSON"
    if report.get("failed") or proc.returncode:
        return report, f"{script} exited {proc.returncode}: {str(report.get('error', 'see raw JSON'))[:300]}"
    return report, None


def micro_metrics(report):
    for fixture, data in report.get("fixtures", {}).items():
        for mode, group in data.get("modes", {}).items():
            for phase in ("cold", "warm"):
                for case, row in group.get(phase, {}).items():
                    yield f"{fixture} {mode} {phase} {case}", row["samples_ns"]


def checkout_metrics(report):
    for count, group in report.get("batches", {}).items():
        for name, row in group.get("rows", {}).items():
            yield f"{count} orders {name}", row["samples_ns"]


def laravel_metrics(report):
    for name, samples in report.get("samples", {}).items():
        yield f"{name} per request", [s["warm_ns"] / report["requests"] for s in samples]


def laravel_builds(phpc, app, dest):
    """Build reusable Composer variants; return compare.py flags for those that built."""
    flags, errors = [], []
    dest.mkdir(parents=True, exist_ok=True)
    # The harness proves the extension loaded through the fixture's one-line
    # Pricing wrappers. PHPC_COST_MODEL=0 keeps them native on both sides;
    # compilers before #353 treat it as their default.
    env = dict(os.environ, PHPC_COST_MODEL="0")
    for name, options in (("control", []), ("http", ["--laravel-http"])):
        proc = subprocess.run([phpc, "build", "--composer", *options, app / "request.php", dest / name],
                              cwd=ROOT, capture_output=True, text=True, env=env)
        if proc.returncode:
            errors.append(f"{name} build exited {proc.returncode}: {proc.stderr.strip()[-300:]}")
        else:
            flags += [f"--{name}", dest / name]
    return flags, errors


def micro(args, work, errors):
    q = args.quick
    flags = ["--cold", 3 if q else 10, "--rounds", 1, "--warmups", 1 if q else 2,
             "--samples", 3 if q else 10, "--iterations", 2000 if q else 50000]
    return "benchmarks/run.py", micro_metrics, lambda side: flags


def checkout(args, work, errors):
    flags = ["--rounds", 1 if args.quick else 3, "--sizes", *([1, 100] if args.quick else [1, 1000, 10000])]
    return "benchmarks/checkout/batch.py", checkout_metrics, lambda side: flags


def laravel(args, work, errors):
    projects = Path(args.laravel_fixtures).resolve() if args.laravel_fixtures else work / "projects"
    if not args.laravel_fixtures:
        subprocess.run([ROOT / "examples/frameworks/setup.sh", projects], cwd=ROOT, check=True)
    app = projects / "laravel"
    builds = {}
    for side in SIDES:
        builds[side], failures = laravel_builds(args.phpc[side], app, work / side)
        errors[side] += failures
    flags = ["--rounds", 1 if args.quick else 3, "--requests", 50 if args.quick else 500,
             "--phase-rounds", 0, "--stock", app]
    return "benchmarks/laravel/compare.py", laravel_metrics, lambda side: flags + builds[side]


SUITES = dict(micro=micro, checkout=checkout, laravel=laravel)


def percentile(values, p):
    ordered = sorted(values)
    return ordered[max(math.ceil(len(ordered) * p / 100) - 1, 0)]


def describe(values):
    p50 = statistics.median(values)
    spread = (percentile(values, 75) - percentile(values, 25)) / p50 if p50 else 0
    return dict(n=len(values), p50=p50, p95=percentile(values, 95), spread=spread)


def compare(base, head):
    rows = []
    for name, samples in head.items():
        row = dict(name=name, head=describe(samples))
        if base.get(name):
            row["base"] = describe(base[name])
            row["ratio"] = row["head"]["p50"] / row["base"]["p50"]
            # Changes within the larger interquartile spread, or 5%, are treated as noise.
            row["band"] = max(NOISE, row["base"]["spread"], row["head"]["spread"])
            change = row["ratio"] - 1
            row["verdict"] = ("slower" if change > row["band"] else "faster" if change < -row["band"]
                              else "no significant change")
        else:
            row["verdict"] = "head only"
        rows.append(row)
    return rows


def duration(ns):
    for unit, scale in (("s", 1e9), ("ms", 1e6), ("µs", 1e3)):
        if ns >= scale:
            return f"{ns / scale:,.2f} {unit}"
    return f"{ns:,.0f} ns"


def table(rows):
    lines = ["| Benchmark | Base p50 | Head p50 | Base p95 | Head p95 | Head/base | Change | Noise band | Result |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        b, h = r.get("base"), r["head"]
        cells = [r["name"], duration(b["p50"]) if b else "—", duration(h["p50"]),
                 duration(b["p95"]) if b else "—", duration(h["p95"])]
        if b:
            cells += [f"{r['ratio']:.3f}", f"{(r['ratio'] - 1) * 100:+.1f}%", f"±{r['band'] * 100:.1f}%"]
        else:
            cells += ["—"] * 3
        mark = {"slower": "🔴 slower", "faster": "🟢 faster"}.get(r["verdict"], r["verdict"])
        lines.append("| " + " | ".join(cells + [mark]) + " |")
    return "\n".join(lines)


def markdown(results, meta, detailed=True):
    out = [MARKER, "## phpc benchmark comparison", "",
           f"Base `{meta['labels']['base']}` vs head `{meta['labels']['head']}` on {meta['platform']}, "
           f"{meta['cpus']} CPUs, {meta['php']}. {meta['rounds']} alternating rounds per suite.", "",
           "> Shared CI runners are noisy. Treat changes inside the noise band as no change, and use the "
           "`stock` rows (identical PHP on both sides) as a drift check. These numbers are not comparable "
           "with the macOS results in `benchmarks/`. This report never fails the build.", ""]
    digests = meta.get("compiler_sha256", {})
    if digests and digests["base"] == digests["head"]:
        out += ["> Base and head use byte-identical compilers, so only harness and fixture changes "
                "can show up here.", ""]
    for name, suite in results.items():
        rows = suite["rows"]
        counts = {v: sum(r["verdict"] == v for r in rows) for v in ("faster", "slower", "no significant change", "head only")}
        status = ", ".join(f"{n} {v}" for v, n in counts.items() if n) or "no rows"
        out.append(f"### {name} ({suite['seconds']:.0f} s): {status}")
        out += [f"- ⚠️ {side}: {error}" for side in SIDES for error in suite["errors"][side]]
        flagged = [r for r in rows if r["verdict"] in ("faster", "slower")]
        drift = [abs(r["ratio"] - 1) * 100 for r in flagged if "stock" in r["name"]]
        if drift:
            out.append(f"- ⚠️ Stock PHP rows moved by up to {max(drift):.1f}% with identical code on both "
                       "sides. The runner drifted, so treat the other flags in this suite with caution.")
        if flagged:
            out += ["", table(flagged)]
        if detailed and rows:
            out += ["", "<details><summary>All rows</summary>", "", table(rows), "", "</details>"]
        out.append("")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="checkout directory or phpc executable")
    parser.add_argument("--head", required=True, help="checkout directory or phpc executable")
    parser.add_argument("--out", required=True, type=Path, help="output directory")
    parser.add_argument("--suites", nargs="+", choices=list(SUITES), default=list(SUITES))
    parser.add_argument("--rounds", type=int, default=4, help="alternating base/head runs per suite")
    parser.add_argument("--laravel-fixtures", help="existing examples/frameworks/setup.sh output")
    parser.add_argument("--quick", action="store_true", help="tiny sizes for a local smoke test")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    raw = args.out / "raw"
    raw.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="phpc-bench-") as tmp:
        work = Path(tmp)
        args.phpc, labels = {}, {}
        for side in SIDES:
            args.phpc[side], labels[side] = compiler(getattr(args, side), side, work / "bin")
        php = subprocess.run(["php", "-n", "-v"], capture_output=True, text=True).stdout.splitlines()[0]
        digests = {side: hashlib.sha256(args.phpc[side].read_bytes()).hexdigest() for side in SIDES}
        meta = dict(labels=labels, compiler_sha256=digests, platform=platform.platform(),
                    cpus=os.cpu_count(), php=php, rounds=args.rounds, load_before=os.getloadavg())
        samples = {side: {} for side in SIDES}
        results, head_failed = {}, False
        for suite in args.suites:
            start = time.monotonic()
            errors = {side: [] for side in SIDES}
            merged = {side: {} for side in SIDES}
            try:
                script, metrics, suite_args = SUITES[suite](args, work, errors)
            except (OSError, subprocess.CalledProcessError) as error:
                errors["head"].append(f"setup failed: {error}")
                script = None
            for i in range(args.rounds if script else 0):
                for side in (SIDES if i % 2 == 0 else reversed(SIDES)):
                    print(f"{suite} round {i + 1}: {side}", file=sys.stderr, flush=True)
                    report, error = harness(script, suite_args(side), args.phpc[side],
                                            raw / f"{suite}-{side}-{i + 1}.json")
                    if error:
                        errors[side].append(f"round {i + 1}: {error}")
                    for name, values in metrics(report):
                        merged[side].setdefault(name, []).extend(values)
            head_failed |= bool(errors["head"])
            for side in SIDES:
                samples[side][suite] = merged[side]
            results[suite] = dict(rows=compare(merged["base"], merged["head"]), errors=errors,
                                  seconds=time.monotonic() - start)
        meta["load_after"] = os.getloadavg()

    for side in SIDES:
        report = dict(meta, side=side, label=labels[side], samples_ns=samples[side],
                      errors={s: r["errors"][side] for s, r in results.items()})
        (args.out / f"{side}.json").write_text(json.dumps(report, indent=2))
    (args.out / "comparison.json").write_text(json.dumps(dict(meta, suites=results), indent=2))
    summary = markdown(results, meta)
    if len(summary) > COMMENT_LIMIT:
        summary = markdown(results, meta, detailed=False) + "\nFull tables are in the workflow artifact.\n"
    (args.out / "summary.md").write_text(summary)
    print(summary)
    return int(head_failed)


if __name__ == "__main__":
    sys.exit(main())

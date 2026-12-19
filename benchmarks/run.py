"""Compare stock PHP and reusable release builds. JSON on stdout."""
import argparse
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
PHP = ["php", "-n", "-d", "display_errors=stderr"]
WRAPPER_TRACE = "phpc_native_1 native\nphpc_native_0 native\n"
BATCH_TRACE = "phpc_native_2 native\n"


def invoke(cmd, trace=None, **variables):
    env = os.environ.copy()
    env.pop("PHPC_TRACE", None)
    env.update(variables)
    if trace is not None:
        env["PHPC_TRACE"] = "1"
    start = time.perf_counter_ns()
    proc = subprocess.run(cmd, capture_output=True, env=env, timeout=60)
    ns = time.perf_counter_ns() - start
    if proc.returncode or proc.stderr != (trace or "").encode():
        raise ValueError(f"exit {proc.returncode}, stderr ({len(proc.stderr)} bytes) {proc.stderr[:500]!r}, "
                         f"stdout {proc.stdout[:200]!r}, expected stderr ({len(trace or '')} bytes) "
                         f"{(trace or '')[:500]!r}")
    return proc.stdout, ns


def release():
    # PHPC_BINARY runs this harness against a prebuilt compiler, such as an older commit's.
    if os.environ.get("PHPC_BINARY"):
        return Path(os.environ["PHPC_BINARY"]).resolve(strict=True), 0
    cmd = ["cargo", "build", "--release", "--locked", "--message-format=json-render-diagnostics"]
    start = time.perf_counter_ns()
    build = subprocess.run(cmd, cwd=HERE.parent, stdout=subprocess.PIPE, check=True)
    ns = time.perf_counter_ns() - start
    for line in build.stdout.splitlines():
        item = json.loads(line)
        if item.get("executable") and item["target"]["name"] == "phpc":
            return Path(item["executable"]), ns
    raise ValueError("Cargo did not report a phpc executable")


def modes():
    loaded, _ = invoke(PHP + ["-r", "echo (int) extension_loaded('Zend OPcache');"])
    cache = PHP + ([] if loaded == b"1" else ["-d", "zend_extension=opcache"])
    cache += ["-d", "opcache.enable_cli=1", "-d", "opcache.file_update_protection=0"]
    return {
        "plain": PHP + ["-d", "opcache.enable_cli=0"],
        "opcache": cache + ["-d", "opcache.jit=off", "-d", "opcache.jit_buffer_size=0"],
        "jit": cache + ["-d", "opcache.jit=tracing", "-d", "opcache.jit_buffer_size=32M"],
    }


def check_mode(mode, data):
    if not isinstance(data, dict):
        raise ValueError(f"invalid mode report: {str(data)[:200]}")
    actual = {key: data.get(key) for key in ("opcache", "cached", "jit")}
    if actual != dict(opcache=mode != "plain", cached=mode != "plain", jit=mode == "jit"):
        raise ValueError(f"requested {mode}, observed {actual}")
    return actual


def cold(cmd, script, trace=None):
    output, ns = invoke(cmd + [script], trace)
    if output != b"3\n":
        raise ValueError(f"unexpected cold output {output[:200]!r}")
    return [ns]


def warm(cmd, script, mode, iterations, warmups, samples, trace=None, *, expected=None):
    args = [HERE / "warm.php", script, str(iterations), str(warmups), str(samples)]
    data = json.loads(invoke(cmd + args, trace)[0])
    check_mode(mode, data)
    if expected is None:
        cycles, tail = divmod(iterations, 256)
        expected = 3 * (cycles * 255 * 128 + tail * (tail + 1) // 2)
    if data.get("checksums") != [expected] * (warmups + samples):
        raise ValueError(f"expected checksums of {expected}, got {str(data.get('checksums'))[:100]}")
    ns = data.get("elapsed_ns")
    if not isinstance(ns, list) or len(ns) != samples or not all(type(t) is int and t > 0 for t in ns):
        raise ValueError("invalid batch durations")
    return ns


def trace_for(name, iterations):
    if name in ("wrappers", "direct"):
        return WRAPPER_TRACE * iterations
    return BATCH_TRACE if name == "batch" else ""


def preflight(name, cmd, script, mode, iterations, *, trace=None):
    # Check the whole loop at scale, but bound per-operation trace output.
    count = max(257, iterations) if name == "batch" else 257
    if trace is None:
        trace = trace_for(name, 1)
    warm(cmd, script, mode, count, 1, 1, trace * (1 if name == "batch" else count) * 2)
    warm(cmd, script, mode, iterations, 1, 1)


def measure(cases, rounds, run, batch_size, samples):
    rows = {name: {"samples_ns": [], "failures": 0, "errors": []} for name in cases}
    for i in range(rounds):
        order = list(cases) if i % 2 == 0 else list(reversed(cases))
        for name in order:
            row = rows[name]
            try:
                row["samples_ns"].extend(run(*cases[name]))
            except (ValueError, subprocess.TimeoutExpired) as e:
                row["failures"] += samples
                row["errors"].append(f"round {i + 1}: {e}")
    for row in rows.values():
        times = sorted(row["samples_ns"])
        if times:
            for p in (50, 95, 99, 100):
                row[f"p{p}_ns"] = times[math.ceil(len(times) * p / 100) - 1]
            row["iterations_per_second"] = batch_size * len(times) * 1e9 / sum(times)
    return rows


def dynamic_trace(phpc, source):
    # Inspect before building so a missing extension cannot silently turn a
    # native comparison into a Zend-only one. Older compilers select neither arrow.
    plan = json.loads(invoke([phpc, "inspect", source])[0])
    if plan == []:
        return ""
    if not isinstance(plan, list) or len(plan) != 2:
        raise ValueError(f"unexpected dynamic plan: {plan}")
    for index, (entry, op) in enumerate(zip(plan, ("checked_add", "checked_mul"))):
        if not (isinstance(entry, dict) and str(entry.get("function")).startswith("{closure}@")
                and entry.get("operation") == op and entry.get("trace") == f"phpc_native_{index}"):
            raise ValueError(f"unexpected dynamic helper: {entry}")
    return WRAPPER_TRACE


def prepare(source, tmp, phpc, result):
    if source.stem == "arithmetic":
        # Stop prefix recognition just before batch, leaving the hot loop intact.
        original = source.read_text()
        marker = "function batch("
        if original.count(marker) != 1:
            raise ValueError("arithmetic batch declaration changed")
        control = tmp / "wrappers.php"
        control.write_text(original.replace(marker, ";\n\n" + marker))
        sources = {"wrappers": (control, WRAPPER_TRACE), "batch": (source, BATCH_TRACE)}
        # These rows measure the native entry itself. The default cost rule
        # leaves one-operation wrappers in Zend; compilers before #353 already
        # select them and treat PHPC_COST_MODEL=0 as their default.
        options = {"PHPC_COST_MODEL": "0"}
    else:
        # The dynamic row measures the default build, whatever it selects.
        options = {}
        sources = {"build": (source, dynamic_trace(phpc, source))}

    cases = {"stock": ([], source)}
    builds = result["builds"] = {}
    for name, (script, trace) in sources.items():
        native = bool(trace)
        dest = tmp / name
        _, cost = invoke([phpc, "build", script, dest], **options)
        sizes = {f.name: f.stat().st_size for f in dest.iterdir() if f.is_file()}
        if "main.php" not in sizes or native != ("native.so" in sizes):
            raise ValueError(f"{name}: unexpected artifacts: {sizes}")
        extension = ["-d", f"extension={dest / 'native.so'}"] if native else []
        cases[name] = (extension, dest / "main.php")
        builds[name] = dict(build_ns=cost, source_bytes=script.stat().st_size, files_bytes=sizes,
                            total_bytes=sum(sizes.values()), expected_build_trace=trace,
                            runtime_bytes=sizes["main.php"] + sizes.get("native.so", 0))
    return cases


def benchmark(source, tmp, phpc, available, args, result):
    prepared = prepare(source, tmp, phpc, result)
    result["modes"] = {}
    failed = False
    for mode, cmd in available.items():
        cases = {name: (cmd + flags, script) for name, (flags, script) in prepared.items()}
        group = result["modes"][mode] = {}
        try:
            for name, (cli, script) in cases.items():
                trace = "" if name == "stock" else result["builds"][name]["expected_build_trace"]
                cold(cli, script, trace)
                preflight(name, cli, script, mode, args.iterations, trace=trace)
        except (ValueError, subprocess.TimeoutExpired) as e:
            group["preflight_error"] = f"{name}: {e}"
            failed = True
            continue
        group["cold"] = measure(cases, args.cold, cold, 1, 1)

        def run_warm(cli, script):
            return warm(cli, script, mode, args.iterations, args.warmups, args.samples)

        group["warm"] = measure(cases, args.rounds, run_warm, args.iterations, args.samples)
        failed |= any(row["failures"] for phase in group.values() for row in phase.values())
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default in dict(cold=20, rounds=2, warmups=3, samples=10, iterations=50000).items():
        parser.add_argument("--" + name, type=int, default=default, help=f"default {default}")
    args = parser.parse_args()
    if min(vars(args).values()) < 1:
        parser.error("all counts must be positive")

    phpc, build_ns = release()
    report = dict(platform=platform.platform(), cpus=os.cpu_count(), load_before=os.getloadavg(),
                  php=shutil.which("php"),
                  version=invoke(PHP + ["-v"])[0].decode().strip(),
                  php_config=invoke(["php-config", "--version"])[0].decode().strip(),
                  cargo_build_ns=build_ns, settings=vars(args), modes={}, fixtures={})
    available = {}
    failed = False
    for mode, cmd in modes().items():
        entry = report["modes"][mode] = {"command": cmd}
        try:
            entry["observed"] = check_mode(mode, json.loads(invoke(cmd + [HERE / "warm.php"])[0]))
            available[mode] = cmd
        except (ValueError, subprocess.TimeoutExpired) as e:
            entry["unsupported"] = str(e)
            print(f"{mode} unsupported: {e}", file=sys.stderr)
            failed |= mode == "plain"

    with tempfile.TemporaryDirectory() as tmp:
        for name in ("arithmetic", "dynamic"):
            result = report["fixtures"][name] = {}
            try:
                failed |= benchmark(HERE / f"{name}.php", Path(tmp), phpc, available, args, result)
            except (ValueError, subprocess.TimeoutExpired) as e:
                result["build_error"] = str(e)
                failed = True
    report["load_after"] = os.getloadavg()
    report["failed"] = failed
    print(json.dumps(report, indent=2))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

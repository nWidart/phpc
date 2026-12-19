"""Measure single-call overhead of phpc builds against stock PHP.

Writes the full report with raw samples to --output (outside the repository,
mode 0600) and prints a summary without raw samples on stdout.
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

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FIXTURE = HERE / "fixture.php"
DRIVER = HERE / "driver.php"
VARIANTS = ("stock", "build")
CASES = ("native", "fallback", "ordinary")
# Return value per call, identical for stock PHP and a correct build.
EXPECTED = {"native": 5, "fallback": 100, "ordinary": 1}
CONTROL = 2  # the control loop adds $a = 2 per iteration
NATIVE_FUNCTION = "clamp"
TRACE_CALLS = 257
TIMEOUT = 120


def clean_env(path=None, trace=False):
    """Drop inherited PHPC_* settings so only this run controls the compiler and trace."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PHPC_")}
    if path:
        env["PATH"] = path
    if trace:
        env["PHPC_TRACE"] = "1"
    return env


def execute(cmd, env, expect_stderr=b""):
    start = time.perf_counter_ns()
    proc = subprocess.run([str(c) for c in cmd], capture_output=True, env=env, timeout=TIMEOUT)
    elapsed = time.perf_counter_ns() - start
    if proc.returncode or proc.stderr != expect_stderr:
        raise ValueError(f"{Path(str(cmd[0])).name} exit {proc.returncode}, stderr {len(proc.stderr)} bytes "
                         f"{proc.stderr[:300]!r}, expected {len(expect_stderr)} bytes {expect_stderr[:120]!r}")
    return proc.stdout, elapsed


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def percentiles(values):
    """Nearest-rank percentiles; p100 is the maximum."""
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    row = {"n": len(ordered)}
    for p in (50, 95, 99, 100):
        row[f"p{p}"] = ordered[math.ceil(len(ordered) * p / 100) - 1]
    return row


def round_order(units, index):
    """Rotate the start each round and reverse every other round."""
    offset = (index // 2) % len(units)
    order = list(units[offset:]) + list(units[:offset])
    return order[::-1] if index % 2 else order


def expected_trace(trace_id, variant, case, calls):
    if variant == "stock" or case in ("none", "ordinary"):
        return b""
    outcome = "native" if case == "native" else "fallback"
    return f"{trace_id} {outcome}\n".encode() * calls


def check_mode(mode, data):
    actual = {key: data.get(key) for key in ("opcache", "cached", "jit")}
    wanted = dict(opcache=mode != "plain", cached=mode != "plain", jit=mode == "jit")
    if actual != wanted:
        raise ValueError(f"requested {mode}, observed {actual}")


def validate(data, mode, case, warmups, samples, calls):
    """Check one driver report and return it. Every batch, warmups included, must match."""
    if not isinstance(data, dict):
        raise ValueError(f"invalid driver report: {str(data)[:200]}")
    check_mode(mode, data)
    if case == "none":
        if data.get("first_ns") is not None or data.get("first_result") is not None or warmups + samples:
            raise ValueError("unexpected call in the none case")
    else:
        if data.get("first_result") != EXPECTED[case]:
            raise ValueError(f"{case}: first call returned {data.get('first_result')!r}")
        if type(data.get("first_ns")) is not int or data["first_ns"] < 0:
            raise ValueError(f"{case}: invalid first-call time")
    batches = warmups + samples
    if data.get("control_checksums") != [CONTROL * calls] * batches:
        raise ValueError(f"{case}: control checksums {str(data.get('control_checksums'))[:100]}")
    if data.get("checksums") != [EXPECTED.get(case, 0) * calls] * batches:
        raise ValueError(f"{case}: checksums {str(data.get('checksums'))[:100]}")
    for key in ("control_ns", "case_ns"):
        values = data.get(key)
        if not isinstance(values, list) or len(values) != samples or \
                not all(type(t) is int and t > 0 for t in values):
            raise ValueError(f"{case}: invalid {key}")
    timer = data.get("timer_ns")
    if not isinstance(timer, list) or not timer or not all(type(t) is int and t >= 0 for t in timer):
        raise ValueError("invalid timer probe")
    return data


class Harness:
    def __init__(self, php, phpc, path, tmp):
        self.php, self.phpc, self.path, self.tmp = php, phpc, path, tmp
        self.trace_id = None
        self.scripts = {}

    def env(self, trace=False):
        return clean_env(self.path, trace)

    def modes(self):
        base = [self.php, "-n", "-d", "display_errors=stderr"]
        loaded, _ = execute(base + ["-r", "echo (int) extension_loaded('Zend OPcache');"], self.env())
        cache = base + ([] if loaded == b"1" else ["-d", "zend_extension=opcache"])
        cache += ["-d", "opcache.enable_cli=1", "-d", "opcache.file_update_protection=0"]
        return {
            "plain": base + ["-d", "opcache.enable_cli=0"],
            "opcache": cache + ["-d", "opcache.jit=off", "-d", "opcache.jit_buffer_size=0"],
            "jit": cache + ["-d", "opcache.jit=tracing", "-d", "opcache.jit_buffer_size=32M"],
        }

    def prepare(self, report):
        plan = json.loads(execute([self.phpc, "inspect", FIXTURE], self.env())[0])
        functions = [entry.get("function") for entry in plan] if isinstance(plan, list) else plan
        if functions != [NATIVE_FUNCTION]:
            raise ValueError(f"expected phpc to select only {NATIVE_FUNCTION}, got {functions}")
        self.trace_id = plan[0]["trace"]
        dest = self.tmp / "build"
        build_ns = self.build(dest)
        files = {f.name: f.stat().st_size for f in dest.iterdir() if f.is_file()}
        if not {"main.php", "native.so"} <= files.keys():
            raise ValueError(f"unexpected build artifacts: {files}")
        self.scripts = {
            "stock": ([], FIXTURE),
            "build": (["-d", f"extension={dest / 'native.so'}"], dest / "main.php"),
        }
        report["build"] = dict(plan=plan, build_ns=build_ns, files_bytes=files,
                               native_sha256=sha256(dest / "native.so"))

    def build(self, dest):
        start = time.perf_counter_ns()
        proc = subprocess.run([str(self.phpc), "build", str(FIXTURE), str(dest)],
                              capture_output=True, env=self.env(), timeout=600)
        if proc.returncode:
            raise ValueError(f"phpc build failed: {proc.stderr[-500:]!r}")
        return time.perf_counter_ns() - start

    def command(self, cli, variant, case, warmups, samples, calls):
        flags, script = self.scripts[variant]
        return cli + flags + [DRIVER, script, case, str(warmups), str(samples), str(calls)]

    def run(self, cli, mode, variant, case, warmups=0, samples=0, calls=0, trace=False):
        expect = b""
        if trace:
            total = (0 if case == "none" else 1) + (warmups + samples) * calls
            expect = expected_trace(self.trace_id, variant, case, total)
        out, wall = execute(self.command(cli, variant, case, warmups, samples, calls),
                            self.env(trace), expect)
        return validate(json.loads(out), mode, case, warmups, samples, calls), wall

    def preflight(self, cli, mode, calls, proof):
        """Prove dispatch with an exact trace, then check untraced results at full size."""
        for variant in VARIANTS:
            for case in ("none",) + CASES:
                if case == "none":
                    self.run(cli, mode, variant, case, trace=True)
                    total = 0
                else:
                    self.run(cli, mode, variant, case, 1, 1, TRACE_CALLS, trace=True)
                    self.run(cli, mode, variant, case, 1, 1, calls)
                    total = 1 + 2 * TRACE_CALLS
                lines = expected_trace(self.trace_id, variant, case, total).count(b"\n")
                proof[f"{variant}/{case}"] = dict(calls=total, trace_lines=lines,
                                                  outcome=self.outcome(variant, case))

    @staticmethod
    def outcome(variant, case):
        if variant == "stock" or case in ("none", "ordinary"):
            return "zend"
        return case


def timer_probe(row, values):
    """Keep the median back-to-back hrtime read and the smallest nonzero step (the clock tick)."""
    row["timer_ns"].append(statistics.median(values))
    ticks = [t for t in values if t > 0]
    if ticks:
        row["timer_tick_ns"].append(min(ticks))


def measure_mode(h, cli, mode, args, group):
    units_cold = [(v, c) for v in VARIANTS for c in ("none",) + CASES]
    units_warm = [(v, c) for v in VARIANTS for c in CASES]
    raw = group["raw"] = {"cold": {}, "warm": {}}
    for v, c in units_cold:
        raw["cold"][f"{v}/{c}"] = dict(process_ns=[], first_call_ns=[], timer_ns=[], timer_tick_ns=[], errors=[])
    for v, c in units_warm:
        raw["warm"][f"{v}/{c}"] = dict(case_ns=[], control_ns=[], timer_ns=[], timer_tick_ns=[], errors=[])
    group["order"] = {"cold": [], "warm": []}

    group["load_before"] = os.getloadavg()
    for index in range(args.cold):
        order = round_order(units_cold, index)
        group["order"]["cold"].append([f"{v}/{c}" for v, c in order])
        for v, c in order:
            row = raw["cold"][f"{v}/{c}"]
            try:
                data, wall = h.run(cli, mode, v, c)
            except (ValueError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
                row["errors"].append(f"round {index + 1}: {error}")
                continue
            row["process_ns"].append(wall)
            timer_probe(row, data["timer_ns"])
            if data["first_ns"] is not None:
                row["first_call_ns"].append(data["first_ns"])
    group["load_between"] = os.getloadavg()
    for index in range(args.rounds):
        order = round_order(units_warm, index)
        group["order"]["warm"].append([f"{v}/{c}" for v, c in order])
        for v, c in order:
            row = raw["warm"][f"{v}/{c}"]
            try:
                data, _ = h.run(cli, mode, v, c, args.warmups, args.samples, args.calls)
            except (ValueError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
                row["errors"].append(f"round {index + 1}: {error}")
                continue
            row["case_ns"].extend(data["case_ns"])
            row["control_ns"].extend(data["control_ns"])
            timer_probe(row, data["timer_ns"])
    group["load_after"] = os.getloadavg()


def summarize(group, calls):
    summary = {"cold": {}, "warm": {}}
    for key, row in group["raw"]["cold"].items():
        summary["cold"][key] = dict(process_ns=percentiles(row["process_ns"]),
                                    first_call_ns=percentiles(row["first_call_ns"]),
                                    failures=len(row["errors"]))
    for key, row in group["raw"]["warm"].items():
        per_call = [t / calls for t in row["case_ns"]]
        control = [t / calls for t in row["control_ns"]]
        # Each case batch is paired with the control batch just before it in the same process.
        net = [a - b for a, b in zip(per_call, control)]
        summary["warm"][key] = dict(ns_per_call=percentiles(per_call),
                                    control_ns_per_iteration=percentiles(control),
                                    net_ns_per_call=percentiles(net),
                                    failures=len(row["errors"]))
    # Unpaired: stock and build run in separate processes.
    summary["build_minus_stock_p50"] = {
        phase: {case: {metric: build[metric]["p50"] - stock[metric]["p50"]
                       for metric in build if isinstance(build[metric], dict) and "p50" in build[metric]
                       and "p50" in stock[metric]}
                for case in ("none",) + CASES
                for build, stock in [(summary[phase].get(f"build/{case}"), summary[phase].get(f"stock/{case}"))]
                if build and stock}
        for phase in ("cold", "warm")}
    timers = [t for section in group["raw"].values() for row in section.values() for t in row["timer_ns"]]
    ticks = [t for section in group["raw"].values() for row in section.values() for t in row["timer_tick_ns"]]
    summary["timer_read_ns"] = percentiles(timers)
    summary["timer_tick_ns"] = min(ticks) if ticks else None
    for key in ("load_before", "load_between", "load_after"):
        summary[key] = group.get(key)
    return summary


def failures(group):
    return sum(len(row["errors"]) for section in group.get("raw", {}).values() for row in section.values())


def private_output(path):
    path = Path(path).resolve()
    if path == REPO or REPO in path.parents:
        raise ValueError(f"refusing to write raw samples inside the repository: {path}")
    return path


def git_revision():
    try:
        rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True,
                             text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True,
                                    text=True, check=True).stdout.strip())
        return dict(revision=rev, dirty=dirty)
    except (OSError, subprocess.CalledProcessError):
        return dict(revision=None, dirty=None)


def resolve_tools(args):
    path = os.environ.get("PATH", "")
    if args.php_bin:
        bindir = args.php_bin.resolve(strict=True)
        path = f"{bindir}{os.pathsep}{path}"
    php = shutil.which("php", path=path)
    config = shutil.which("php-config", path=path)
    if not php:
        raise ValueError("php not found")
    return Path(php).resolve(), Path(config).resolve() if config else None, path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", required=True, help="private JSON report with raw samples, outside the repository")
    parser.add_argument("--phpc", type=Path, default=REPO / "target/release/phpc")
    parser.add_argument("--php-bin", type=Path,
                        help="directory holding php and php-config, put first on PATH for builds and runs")
    parser.add_argument("--modes", default="plain,opcache,jit")
    for name, default in dict(cold=30, rounds=10, warmups=3, samples=10, calls=100000).items():
        parser.add_argument("--" + name, type=int, default=default, help=f"default {default}")
    args = parser.parse_args(argv)
    modes = [m for m in args.modes.split(",") if m]
    if not modes or set(modes) - {"plain", "opcache", "jit"}:
        parser.error("modes must be a comma list of plain, opcache and jit")
    if min(args.cold, args.rounds, args.samples, args.calls) < 1 or args.warmups < 0:
        parser.error("counts must be positive")
    try:
        output = private_output(args.output)
    except ValueError as error:
        parser.error(str(error))

    report = dict(settings={k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()},
                  started=time.strftime("%Y-%m-%dT%H:%M:%S%z"), platform=platform.platform(),
                  machine=platform.machine(), cpus=os.cpu_count(), checkout=git_revision(),
                  fixture_sha256=sha256(FIXTURE), driver_sha256=sha256(DRIVER),
                  modes={}, failed=True)
    try:
        php, config, path = resolve_tools(args)
        phpc = args.phpc.resolve(strict=True)
        report["tools"] = dict(php=str(php), php_sha256=sha256(php),
                               php_version=execute([php, "-n", "-v"], clean_env(path))[0].decode().strip(),
                               php_config=str(config) if config else None,
                               phpc=str(phpc), phpc_sha256=sha256(phpc),
                               phpc_version=execute([phpc, "--version"], clean_env(path))[0].decode().strip())
        with tempfile.TemporaryDirectory() as tmp:
            h = Harness(php, phpc, path, Path(tmp).resolve())
            h.prepare(report)
            available = h.modes()
            failed = False
            for mode in modes:
                cli = available[mode]
                group = report["modes"][mode] = dict(command=[str(c) for c in cli], proof={})
                try:
                    probe = json.loads(execute(cli + [DRIVER], h.env())[0])
                    if probe.get("opcache") != (mode != "plain") or probe.get("jit") != (mode == "jit"):
                        raise ValueError(f"unsupported: observed {probe.get('opcache')}/{probe.get('jit')}")
                except (ValueError, subprocess.SubprocessError, json.JSONDecodeError) as error:
                    group["unsupported"] = str(error)
                    failed |= mode == "plain"
                    continue
                try:
                    h.preflight(cli, mode, args.calls, group["proof"])
                except (ValueError, subprocess.SubprocessError, json.JSONDecodeError) as error:
                    group["preflight_error"] = str(error)
                    failed = True
                    continue
                measure_mode(h, cli, mode, args, group)
                group["summary"] = summarize(group, args.calls)
                group["failures"] = failures(group)
                failed |= bool(group["failures"])
        report["failed"] = failed
    except (ValueError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        report["error"] = str(error)
    report["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")

    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(report, f, indent=2)
    summary = {k: v for k, v in report.items() if k != "modes"}
    summary["modes"] = {m: {k: v for k, v in g.items() if k not in ("raw", "order")}
                        for m, g in report["modes"].items()}
    print(json.dumps(summary, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())

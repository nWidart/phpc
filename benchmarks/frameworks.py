"""Install, verify, relocate and time the Composer framework fixtures."""
import argparse
import base64
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
PHPC = ROOT / "target/release/phpc"
SETUP = ROOT / "examples/frameworks/setup.sh"
PHP = ["php", "-n"]
ENTRIES = {"console": "symfony/console.php", "artisan": "laravel/artisan",
           "http": "laravel/request.php"}
CASES = {"quote": "console", "list": "artisan", "json": "http", "blade": "http"}
TOTAL = b"phpc_native_1 native\nphpc_native_0 native\n"
TRACES = {"quote": b"phpc_native_0 native\n", "list": b"", "json": TOTAL, "blade": TOTAL}
EXPECTED = {"quote": b"Subtotal: 3600\n", "json": b'{"currency":"EUR","total":3699}\n',
            "blade": b"<p>Total: 3699 cents (EUR)</p>\n"}
DISPATCH = r"""
require $argv[1].'/vendor/autoload.php';
$pricing = new App\Services\Pricing;
$controller = new App\Http\Controllers\QuoteController;
$n = (int) $argv[2];
$sum = 0;
$start = hrtime(true);
for ($i = 0; $i < $n; ++$i) {
    $sum += $controller->adjust($pricing->total(1200, 3));
}
if (getenv('PHPC_BENCH')) fwrite(STDERR, (hrtime(true)-$start)."\n");
echo $sum, "\n";
"""


def run(cmd, cwd, env, expected=None, trace=None, units=0):
    before = time.perf_counter_ns()
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, timeout=120)
    wall_ns = time.perf_counter_ns() - before
    if proc.returncode or (expected is not None and proc.stdout != expected):
        raise ValueError(f"{cmd[0]} exit {proc.returncode}: {proc.stdout[:200]!r} {proc.stderr[:500]!r}")
    if units:
        if not proc.stderr.rstrip(b"\n").isdigit() or proc.stderr.count(b"\n") != 1:
            raise ValueError(f"missing inner timing: {proc.stderr[:300]!r}")
        return int(proc.stderr) / units
    if proc.stderr != (trace or b""):
        raise ValueError(f"unexpected trace: {proc.stderr[:300]!r}")
    return wall_ns, proc.stdout


def bench(args, tmp, results):
    # TRACES expects the Laravel fixture's one-line Pricing wrappers to stay native.
    env = {"PATH": os.environ["PATH"], "APP_KEY": "base64:" + base64.b64encode(os.urandom(32)).decode(),
           "PHPC_COST_MODEL": "0"}
    commands = {"stock": {}, "hybrid": {}, "standalone": {}}
    environments = {}
    outputs = {}
    for variant in commands:
        state = tmp / variant
        state.mkdir()
        environments[variant] = dict(env, PHPC_STATE_DIR=str(state / "state"), TMPDIR=str(state))
    # Own all installations and remove them before testing the moved executables.
    with tempfile.TemporaryDirectory(dir=tmp) as source:
        apps = Path(source)
        subprocess.run([SETUP, apps], stdout=subprocess.DEVNULL, check=True)
        for name, entry in ENTRIES.items():
            commands["stock"][name] = PHP + [apps / entry]
        for case, name in CASES.items():
            _, out = run(commands["stock"][name] + [case], tmp, environments["stock"], EXPECTED.get(case))
            if case == "list" and (b"Laravel Framework" not in out or b"Available commands:" not in out):
                raise ValueError("unexpected Artisan list")
            outputs[case] = out
            run([PHPC, "run", apps / ENTRIES[name], case], tmp, environments["stock"], out)

        for name, entry in ENTRIES.items():
            path = apps / entry
            _, raw = run([PHPC, "discover", path], tmp, env)
            project = json.loads(raw)
            if project["warnings"]:
                raise ValueError(project["warnings"])
            build = apps / ("build-" + name)
            _, log = run([PHPC, "build", "--composer", path, build], tmp, env)
            results["builds"][name] = log.decode().splitlines()
            commands["hybrid"][name] = PHP + ["-d", f"extension={build}/native.so",
                                           build / "app" / project["entry"]]
            binary = apps / (name + "-exe")
            run([PHPC, "standalone", "--composer", path, binary], tmp, env)
            moved = args.out / name
            binary.rename(moved)
            results["executable_bytes"][name] = moved.stat().st_size
            subprocess.run(["/usr/bin/codesign", "--verify", moved], check=True)
            commands["standalone"][name] = [moved]

        for variant in ("stock", "hybrid"):
            current = commands[variant]
            base = current["http"][:-1]
            current["dispatch"] = base + ["-r", DISPATCH, "--", current["http"][-1].parent]
            venv = environments[variant]
            for case, name in CASES.items():
                trace = TRACES[case] if variant == "hybrid" else b""
                run(current[name] + [case], tmp, dict(venv, PHPC_TRACE="1"), outputs[case], trace)
            run(current["dispatch"] + ["2"], tmp, dict(venv, PHPC_TRACE="1"), b"7398\n",
                TOTAL * 2 if variant == "hybrid" else b"")

        def sample(variant):
            current = commands[variant]
            venv = environments[variant]
            row = results["samples_ns"].setdefault(variant, {})
            for case, name in CASES.items():
                cmd = current[name] + [case]
                wall, _ = run(cmd, tmp, venv, outputs[case])
                row.setdefault(case + "_process", []).append(wall)
                if name == "http":
                    inner = run(cmd + [str(args.requests + 1)], tmp, dict(venv, PHPC_BENCH="1"),
                                outputs[case], units=args.requests)
                    row.setdefault(case + "_request", []).append(inner)
            if "dispatch" in current:
                count = 1_000_000
                inner = run(current["dispatch"] + [str(count)], tmp, dict(venv, PHPC_BENCH="1"),
                            f"{3699 * count}\n".encode(), units=count)
                row.setdefault("dispatch_pair", []).append(inner)

        results["load_start"] = os.getloadavg()
        for i in range(args.rounds):
            for variant in (("stock", "hybrid") if i % 2 == 0 else ("hybrid", "stock")):
                sample(variant)

    results["load_after_host"] = os.getloadavg()
    if apps.exists():
        raise ValueError("installation still present")
    venv = environments["standalone"]
    venv["PATH"] = ""
    sandbox = ["/usr/bin/sandbox-exec", "-p",
               '(version 1)(allow default)(deny file-read* (subpath "/opt/homebrew") (subpath "/usr/local"))']
    for case, name in CASES.items():
        cmd = commands["standalone"][name] + [case]
        elapsed, _ = run(sandbox + cmd, tmp, dict(venv, PHPC_TRACE="1"), outputs[case], TRACES[case])
        results["first_sandboxed_ns"][case] = elapsed
    for _ in range(args.rounds):
        sample("standalone")
    results["load_end"] = os.getloadavg()
    for name, row in results["samples_ns"].items():
        results["stats_ns"][name] = {
            case: [statistics.median(s), sorted(s)[math.ceil(len(s)*.95)-1], max(s)]
            for case, s in row.items()
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new directory for three macOS executables")
    parser.add_argument("--rounds", default=20, type=int)
    parser.add_argument("--requests", default=200, type=int)
    args = parser.parse_args()
    if min(args.rounds, args.requests) < 1:
        parser.error("positive sample sizes required")
    subprocess.run(["cargo", "build", "--release", "--locked"], cwd=ROOT, check=True)
    args.out = args.out.resolve()
    args.out.mkdir()
    report = dict(php=subprocess.check_output(PHP + ["-r", "echo PHP_VERSION;"], text=True),
                  logical_cpus=os.cpu_count(), executable_bytes={}, rounds=args.rounds, requests=args.requests, builds={}, first_sandboxed_ns={},
                  samples_ns={}, stats_ns={}, failed=True)
    try:
        with tempfile.TemporaryDirectory(dir=args.out) as tmp:
            bench(args, Path(tmp), report)
        report["failed"] = False
    finally:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

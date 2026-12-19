"""Compare automatic and JSON-trained VM storage on JSON and held-out Blade over HTTP."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
import os
from pathlib import Path
import platform
import re
import statistics
import tempfile
import time

import dispatch

VARIANTS = ("default", "automatic", "trained", "unrestricted")
# Each variant occupies each position and follows each other variant once.
ORDERS = [tuple(VARIANTS[(i + j) % 4] for j in (0, 1, -1, 2)) for i in range(4)]
CASES = ("json", "blade")
EXTRA_BYTES = 4 * 1024 * 1024
BUDGET = re.compile(r"Module budget: selected (\d+) of (\d+) candidates, executable (\d+) of (\d+) bytes")


def train(work, live):
    # Reuse the training manifests across requests, isolated from preflights and timing.
    env = dict(dispatch.environment(work / "training"), PHPC_TRACE="1", PHPC_VM_TRACE="1")
    log = work / "training.log"
    modules = []
    loads = []
    for _ in range(4):
        with dispatch.serve([live / "default laravel", "--port", "0", "--workers", "1"],
                            live, env, log) as port:
            dispatch.check_response(port, "json")
        lines = log.read_text().splitlines()
        loads.append(dispatch.validate_trace("json", lines)["vm_loads"])
        modules.extend(line for line in lines if line.startswith("phpc_vm "))
    trace = work / "json.trace"
    trace.write_text("\n".join(modules) + "\n")
    counts = Counter(modules)
    return trace, dict(case="json", vm_loads=loads, distinct=len(counts),
                       modules_by_hits=dict(sorted(Counter(counts.values()).items())),
                       sha256=dispatch.digest(trace.read_bytes()))


def link(sdk, work, live, variant, *flags):
    plan = dispatch.run([sdk / "bin/phpc", "build", "--web", *flags, "--trust-laravel", "-o", "../site"],
                        cwd=work / "laravel", env=dict(PATH="/usr/bin:/bin", PHPC_EMBED_RUNTIME=str(sdk)))
    if plan.stderr.decode().splitlines() != [
        'phpc: public/index.php:10 unresolved include expression',
        'phpc: dynamic PDO driver, SDK has ["mysql", "sqlite"], linking ["mysql", "sqlite"]. '
        'Verify the deployment DSN and use --auto-extensions --extension pdo_<driver> to pin a driver',
    ]:
        raise ValueError(f"{variant}: unexpected build diagnostics {plan.stderr!r}")
    moved = (work / "site").rename(live / f"{variant} laravel")
    dispatch.verify_binary(moved)
    return dict(bytes=moved.stat().st_size, sha256=dispatch.digest(moved.read_bytes())), plan.stdout


def build(sdk, fixture, live):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        lock = dispatch.prepare(fixture, work)
        default, _ = link(sdk, work, live, "default")
        trace, training = train(work, live)
        limit = default["bytes"] + EXTRA_BYTES
        option = f"--raw-modules={trace}"
        builds = {"default": default}
        for name, flags in (("automatic", []), ("trained", [option])):
            result, stdout = link(sdk, work, live, name, f"--binary-budget={limit}", *flags)
            lines = [line for line in stdout.decode().splitlines() if line.startswith("Module budget:")]
            match = BUDGET.fullmatch(lines[0]) if len(lines) == 1 else None
            if not match:
                raise ValueError(f"{name}: expected a single module budget report, got {lines!r}")
            selected, candidates, size, cap = map(int, match.groups())
            if not (size == result["bytes"] and default["bytes"] < size <= cap == limit
                    and 0 < selected < candidates):
                raise ValueError(f"{name}: partial selection or size mismatch: {lines[0]}")
            if (candidates <= training["distinct"]) != (name == "trained"):
                raise ValueError(f"{name}: unexpected candidate inventory: {lines[0]}")
            builds[name] = dict(result, limit_bytes=limit, selected=selected, candidates=candidates)
        unrestricted, _ = link(sdk, work, live, "unrestricted", option)
        if unrestricted["bytes"] <= limit:
            raise ValueError("the cap must exclude unrestricted selection")
        stock = dispatch.stock(work)
    return dict(stock=stock, lock_sha256=lock, training=training,
                compiler_sha256=dispatch.digest((sdk / "bin/phpc").read_bytes()),
                sdk_manifest_sha256=dispatch.digest((sdk / "sdk.json").read_bytes()),
                builds=dict(builds, unrestricted=unrestricted))


def measure(live, case, args, raw):
    walls = {v: [] for v in VARIANTS}
    samples = {v: [] for v in VARIANTS}
    loads = []
    with ExitStack() as stack:
        ports = {v: stack.enter_context(dispatch.server(live, v, "laravel", 1)) for v in VARIANTS}
        for port in ports.values():
            dispatch.check_response(port, case)
            dispatch.drive(live, port, case, 2, args.warmup)
        for i in range(args.rounds):
            loads.append(os.getloadavg())
            row = {}
            for v in ORDERS[i % len(ORDERS)]:
                wall, times = row[v] = dispatch.drive(live, ports[v], case, 2, args.requests)
                walls[v].append(wall)
                samples[v].extend(times)
            if raw:
                print(json.dumps(dict(workers=1, case=case, round=i, data=row)), file=raw)
    results = {}
    for v in VARIANTS:
        rates = [2 * args.requests * 1e9 / wall for wall in walls[v]]
        results[v] = dict(walls_ns=walls[v], median_rps=statistics.median(rates),
                          latency=dispatch.summarize(samples[v]))
        if v != "default":
            ratios = [a / b for a, b in zip(walls["default"], walls[v], strict=True)]
            results[v].update(gain_pct_vs_default=(statistics.median(ratios) - 1) * 100,
                              wins_vs_default=sum(r > 1 for r in ratios))
    return dict(case=case, workers=1, clients=2, requests_per_client=args.requests,
                loads=loads, results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path, help="trusted extracted macOS web SDK")
    parser.add_argument("laravel", type=Path, help="installed examples/frameworks Laravel fixture")
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--requests", type=int, default=20, help="per client per round")
    parser.add_argument("--warmup", type=int, default=10, help="per client")
    parser.add_argument("--raw", type=Path, help="save individual latencies as JSON Lines")
    args = parser.parse_args()
    if args.rounds <= 0 or args.rounds % len(ORDERS) or min(args.requests, args.warmup) <= 0:
        parser.error("use positive counts and a multiple of four rounds")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        live = Path(tmp).resolve()
        dispatch.run(["rustc", "--edition", "2024", "-O", dispatch.HERE / "dispatch_client.rs",
                      "-o", live / "client"])
        report = build(args.sdk.resolve(), args.laravel.resolve(), live)
        report.update(system=platform.platform(), cpus=os.cpu_count(), rounds=args.rounds,
                      orders=ORDERS, warmup=args.warmup,
                      proofs=dispatch.preflight(live, CASES, VARIANTS),
                      repeat_proofs=dispatch.preflight(live, CASES, VARIANTS))
        raw = stack.enter_context(args.raw.open("x")) if args.raw else None
        report["start"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        report["measurements"] = [measure(live, case, args, raw) for case in CASES]
        report["end"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        report["load_end"] = os.getloadavg()
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

"""Check trusted macOS arm64 web SDK archives and compare Zend dispatch over HTTP."""
import argparse
from contextlib import contextmanager, ExitStack
from http.client import HTTPConnection
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import re
import select
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from run import APP, COMPUTE, summarize

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "coverage"))
from dispatch_apps import digest, key, VM
from measure import packages
from parser_app import run
from zend_dispatch import configuration, verify_vm

VARIANTS = ("clang", "call", "hybrid")
ORDERS = list(permutations(VARIANTS))
# Williams design: each build occupies every position once and follows
# every other build once in four rounds.
STORAGE = ("call", "hybrid", "call_selected", "hybrid_selected")
STORAGE_ORDERS = [tuple(STORAGE[(i + j) % 4] for j in (0, 1, -1, 2)) for i in range(4)]
CASES = {
    # application, URL, Accept, exact response body
    "json": ("laravel", "/quote", "application/json", b'{"currency":"EUR","total":3699}'),
    "blade": ("laravel", "/quote", "text/html", b"<p>Total: 3699 cents (EUR)</p>\n"),
    "compute": ("plain", COMPUTE[0], "application/json", COMPUTE[2]),
}


def prepare(source, work):
    lock = ROOT / "examples/frameworks/laravel/composer.lock"
    if ((source / "composer.lock").read_bytes() != lock.read_bytes()
            or packages(lock) != packages(source / "vendor/composer/installed.json")):
        raise ValueError("use the locked examples/frameworks/setup.sh installation")
    app = work / "laravel"
    shutil.copytree(source, app)
    # Restore the stock bootstrap. The web SDK manages state and compiles views.
    (app / "bootstrap/skeleton.php").replace(app / "bootstrap/app.php")
    for path in ("resources/views/welcome.blade.php", "bootstrap/compiled-views.php", "request.php"):
        (app / path).unlink()
    for path in ("bootstrap/cache", "storage/framework/views"):
        (app / path).mkdir(parents=True)
    shutil.copytree(APP, work / "plain")
    return digest(lock.read_bytes())


def environment(state):
    return dict(PATH="", PHPC_STATE_DIR=str(state), APP_KEY=key(), APP_ENV="production",
                APP_DEBUG="false", LOG_CHANNEL="stderr", SESSION_DRIVER="array",
                CACHE_STORE="array", QUEUE_CONNECTION="sync")


@contextmanager
def serve(command, cwd, env, log, stock=False):
    with log.open("wb") as errors, subprocess.Popen(
            command, cwd=cwd, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if stock else errors) as proc:
        try:
            stream = proc.stderr if stock else proc.stdout
            if not select.select([stream], [], [], 40)[0]:
                raise TimeoutError("server not ready")
            match = re.search(rb"http://127\.0\.0\.1:(\d+)", stream.readline())
            if not match:
                raise RuntimeError(f"server failed to start: {log.read_bytes()[-300:]!r}")
            yield int(match[1])
            if proc.poll() is not None:
                raise RuntimeError("server exited during test")
        finally:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
        if not stock and (proc.returncode or (not env.get("PHPC_TRACE") and log.stat().st_size)):
            raise RuntimeError(f"unexpected server exit or diagnostics: {log.read_bytes()[-300:]!r}")


def check_response(port, case):
    app, path, accept, body = CASES[case]
    client = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        client.request("GET", path, headers={"Accept": accept, "Connection": "close"})
        response = client.getresponse()
        actual = response.read()
        if response.status != 200 or actual != body or response.headers.get_content_type() != accept:
            raise ValueError(f"{case}: HTTP {response.status}, unexpected response ({len(actual)} bytes)")
        if app == "laravel" and len(response.headers.get_all("Set-Cookie", [])) != 2:
            raise ValueError("missing Laravel cookies")
    finally:
        client.close()


def stock(work):
    php = Path(shutil.which("php")).resolve()
    for app in ("laravel", "plain"):
        cmd = [php, "-n", "-S", "127.0.0.1:0"]
        if app == "laravel":
            cmd += ["-t", "public"]
        with serve(cmd, work / app, environment(work / "state"), work / "stock.log", True) as port:
            for case in CASES:
                if CASES[case][0] == app:
                    check_response(port, case)
    return run([php, "-n", "-v"]).stdout.decode().splitlines()[0]


def unpack(export, work):
    # Trusted local archives only. Bind each configure log to the payload
    # actually used for linking, not just the label on a dist directory.
    archive, = (export / "dist").glob("phpc-web-sdk-*.tar.gz")
    sha = digest(archive.read_bytes())
    if Path(f"{archive}.sha256").read_text().split() != [sha, archive.name]:
        raise ValueError(f"{archive}: checksum mismatch")
    run(["tar", "-xzf", archive, "-C", work])
    sdk = (work / archive.name[:-7]).rename(work / f"moved-{export.name}")
    for path in ("producer.o", "libphpc.a", "modules.tsv"):
        if (sdk / path).read_bytes() != (export / "install" / path).read_bytes():
            raise ValueError(f"{archive}: mismatched {path}")
    return sdk, {"archive_sha256": sha, "archive_bytes": archive.stat().st_size}


def verify_binary(path):
    run(["codesign", "--verify", path])
    deps = run(["otool", "-L", path]).stdout.decode().splitlines()[1:]
    if not deps or any(not dep.strip().startswith(("/usr/lib/", "/System/Library/")) for dep in deps):
        raise ValueError(f"{path}: unexpected dependencies {deps}")


def link(sdk, work, live, v, app, storage=()):
    # validate_trace expects the fixtures' one-line wrappers to stay native.
    env = dict(PATH="/usr/bin:/bin", PHPC_EMBED_RUNTIME=str(sdk), PHPC_COST_MODEL="0")
    flags = [*storage, "--trust-laravel"] if app == "laravel" else []
    plan = run([sdk / "bin/phpc", "build", "--web", *flags, "-o", "../site"],
               cwd=work / app, env=env)
    # The stock skeleton checks for an optional maintenance file.
    # Its database configuration leaves the PDO driver to deployment.
    warnings = [
        'phpc: public/index.php:10 unresolved include expression',
        'phpc: dynamic PDO driver, SDK has ["mysql", "sqlite"], linking ["mysql", "sqlite"]. '
        'Verify the deployment DSN and use --auto-extensions --extension pdo_<driver> to pin a driver',
    ] if app == "laravel" else []
    if plan.stderr.decode().splitlines() != warnings:
        raise ValueError(f"{v} {app}: {plan.stderr!r}")
    moved = (work / "site").rename(live / f"{v} {app}")
    verify_binary(moved)
    return {**verify_vm(sdk / "bin/php", moved, v.startswith("hybrid")),
            "bytes": moved.stat().st_size, "sha256": digest(moved.read_bytes())}


def selection(live, work):
    # Keep training manifests out of the measured servers' state. Capture
    # startup and a return to the same route after Laravel has written caches.
    modules = []
    for phase in ("first", "repeat"):
        log = work / f"{phase}.log"
        env = dict(environment(work / "training"), PHPC_TRACE="1", PHPC_VM_TRACE="1")
        with serve([live / "call laravel", "--port", "0", "--workers", "1"], live, env, log) as port:
            check_response(port, "json")
        lines = log.read_text().splitlines()
        validate_trace("json", lines)
        modules.extend(line for line in lines if line.startswith("phpc_vm "))
    trace = work / "json.trace"
    trace.write_text("\n".join(sorted(set(modules))) + "\n")
    return trace, len(set(modules))


def build(exports, fixture, live, storage):
    versions = configuration({v: exports / v / "install" for v in VARIANTS})
    report = {"compilers": versions, "builds": {}}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        report["lock_sha256"] = prepare(fixture, work)
        trace = None
        for v in (("call", "hybrid") if storage else VARIANTS):
            sdk, entry = unpack(exports / v, work)
            php = sdk / "bin/php"
            verify_binary(php)
            modules = run([php, "-n", "-m"]).stdout.decode().splitlines()
            tools = {path: digest((sdk / path).read_bytes())
                     for path in ("bin/phpc", "libphpc_server_v1.a")}
            if (report.setdefault("modules", modules) != modules
                    or report.setdefault("tools", tools) != tools):
                raise ValueError(f"{v}: unmatched extensions, compiler or server")
            report["builds"][v] = entry
            entry["laravel"] = link(sdk, work, live, v, "laravel")
            if storage:
                if trace is None:
                    trace, report["selected_modules"] = selection(live, work)
                    report["selection_sha256"] = digest(trace.read_bytes())
                entry["laravel_selected"] = link(sdk, work, live, v + "_selected",
                                                 "laravel", [f"--raw-modules={trace}"])
                if entry["laravel_selected"]["bytes"] <= entry["laravel"]["bytes"]:
                    raise ValueError(f"{v}: selection did not expand the executable")
            else:
                entry["plain"] = link(sdk, work, live, v, "plain")
        # Only stock PHP may populate the source tree's Laravel caches.
        report["stock"] = stock(work)
    return report


def server(live, variant, app, workers, trace=False):
    name = f"{variant} {app}"
    env = environment(live / f"state-{variant}-{app}-{workers}")
    if trace:
        env.update(PHPC_TRACE="1", PHPC_VM_TRACE="1")
    return serve([live / name, "--port", "0", "--workers", str(workers), "--queue", "64"],
                 live, env, live / f"{name}.log")


def validate_trace(case, lines):
    laravel = CASES[case][0] == "laravel"
    native = [line for line in lines if not line.startswith("phpc_vm ")]
    expected = [1, 0] if laravel else [1]
    if native != [f"phpc_native_{i} native" for i in expected]:
        raise ValueError(f"{case}: unexpected dispatch {native[:4]}")
    for path in (["public/index.php", VM["laravel"]] if laravel else ["index.php"]):
        if lines.count("phpc_vm " + path) != 1:
            raise ValueError(f"{case}: missing or repeated VM module {path}")
    if lines.count("phpc_vm resources/views/quote.blade.php") != (case == "blade"):
        raise ValueError(f"{case}: unexpected Blade module count")
    return {"native": native, "vm_loads": len(lines) - len(native),
            "trace_sha256": digest("\n".join(lines).encode())}


def preflight(live, cases, variants):
    proofs = {}
    for case in cases:
        app, _, _, body = CASES[case]
        (live / case).write_bytes(body)
        for v in variants:
            with server(live, v, app, 1, trace=True) as port:
                check_response(port, case)
            trace = (live / f"{v} {app}.log").read_text().splitlines()
            proof = validate_trace(case, trace)
            if proofs.setdefault(case, proof) != proof:
                raise ValueError(f"{case}: {v} trace {proof} differs from {proofs[case]}")
    return proofs


def drive(live, port, case, clients, count):
    _, path, accept, _ = CASES[case]
    cmd = [live / "client", str(port), path, live / case, str(clients), str(count), accept]
    proc = run(cmd)
    data = json.loads(proc.stdout)
    wall, samples = data["wall_ns"], data["samples_ns"]
    if (proc.stderr or type(wall) is not int or len(samples) != clients * count
            or any(type(n) is not int or not 0 < n <= wall for n in samples)):
        raise ValueError(f"{case}: invalid client result")
    return wall, samples


def aggregate(rows):
    results = {}
    rates = {}
    for v in rows[0]:
        batches = [row[v] for row in rows]
        rates[v] = [len(samples) * 1e9 / wall for wall, samples in batches]
        results[v] = {
            "walls_ns": [wall for wall, _ in batches],
            "median_rps": statistics.median(rates[v]),
            "latency": summarize([n for _, samples in batches for n in samples]),
        }
    pairs = [("call", "hybrid")]
    if "clang" in rates:
        pairs.append(("clang", "hybrid"))
    else:
        pairs.extend([("call_selected", "hybrid_selected"),
                      ("call", "call_selected"), ("hybrid", "hybrid_selected")])
    for baseline, candidate in pairs:
        ratios = [h / b for h, b in zip(rates[candidate], rates[baseline], strict=True)]
        results[baseline][candidate + "_gain_pct"] = (statistics.median(ratios) - 1) * 100
        results[baseline][candidate + "_wins"] = sum(r > 1 for r in ratios)
    return results


def measure(live, workers, case, rounds, count, warmup, raw, orders):
    clients = workers * 2
    app = CASES[case][0]
    with ExitStack() as stack:
        ports = {v: stack.enter_context(server(live, v, app, workers)) for v in orders[0]}
        for port in ports.values():
            check_response(port, case)
            drive(live, port, case, clients, warmup)
        rows = []
        loads = []
        for i in range(rounds):
            loads.append(os.getloadavg())
            row = {v: drive(live, ports[v], case, clients, count)
                   for v in orders[i % len(orders)]}
            rows.append(row)
            if raw:
                print(json.dumps(dict(workers=workers, case=case, round=i, data=row)), file=raw)
    return dict(case=case, workers=workers, clients=clients, requests_per_client=count,
                loads=loads, results=aggregate(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exports", type=Path, help="contains {clang,call,hybrid}/{install,dist,...}")
    parser.add_argument("laravel", type=Path, help="installed examples/frameworks Laravel fixture")
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--requests", type=int, default=60, help="per client, 3x on compute")
    parser.add_argument("--warmup", type=int, default=10, help="per client")
    parser.add_argument("--raw", type=Path, help="also save individual latencies as JSON Lines")
    parser.add_argument("--storage", action="store_true",
                        help="compare default and trace-selected storage on one-worker Laravel JSON")
    args = parser.parse_args()
    orders = STORAGE_ORDERS if args.storage else ORDERS
    cases = ("json",) if args.storage else tuple(CASES)
    if args.rounds <= 0 or args.rounds % len(orders) or min(args.requests, args.warmup) <= 0:
        parser.error(f"use positive counts and a multiple of {len(orders)} rounds")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        live = Path(tmp).resolve()
        run(["rustc", "--edition", "2024", "-O", HERE / "dispatch_client.rs", "-o", live / "client"])
        report = build(args.exports.resolve(), args.laravel.resolve(), live, args.storage)
        report.update(system=platform.platform(), cpus=os.cpu_count(), rounds=args.rounds,
                      orders=orders, warmup=args.warmup, measurements=[],
                      proofs=preflight(live, cases, orders[0]))
        if args.storage:
            report["repeat_proofs"] = preflight(live, cases, orders[0])
        raw = stack.enter_context(args.raw.open("x")) if args.raw else None
        report["start"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        for workers in ((1,) if args.storage else (1, 4)):
            for case in cases:
                count = args.requests * (3 if case == "compute" else 1)
                result = measure(live, workers, case, args.rounds, count, args.warmup, raw, orders)
                report["measurements"].append(result)
        report["end"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        report["load_end"] = os.getloadavg()
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

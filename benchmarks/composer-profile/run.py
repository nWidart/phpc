"""Serial held-out Composer comparison. Run from a checkout with coverage/apps installed."""
import argparse
from collections import Counter
import datetime
import hashlib
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "coverage"))
import measure as coverage

APPS = coverage.APPS
MODES = ("stock", "default", "profiled")
SPLITS = {"monolog": "$stream =", "php-parser": "$actions = publicActions(",
          "psr7": "$exports =", "targets": "$space ="}
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PHPC_")}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def shipment(route, weights):
    body = json.dumps(weights, separators=(",", ":"))
    return (f"POST /{route} HTTP/1.1\r\nHost: shop.test\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n\r\n{body}")


def inputs():
    source = (APPS / "php-parser.php").read_text().split("<<<'PHP'\n")[1].split("\nPHP);")[0]
    get = "GET /exports/orders.csv?v=2 HTTP/1.1\r\nHost: shop.test\r\nRange: bytes={}-\r\n\r\n"
    weights = list(range(1, 257)) * 4
    return {
        "monolog": ("11", {"monolog": "42"}),
        "php-parser": (source.replace("showAction", "editAction"), {"php-parser": source}),
        "psr7": (get.format(3), {"psr7": get.format(7)}),
        "targets": ("GET /training", {"targets": "OPTIONS *\nCONNECT example.test:443\nGET /orders"}),
        "shipping": (shipment("domestic", [2, 5, 7]),
                     {route: shipment(route, weights) for route in ("domestic", "compare")}),
    }


def project(base, name):
    root = base / "src"
    root.mkdir(parents=True)
    for file in ("composer.json", "composer.lock"):
        shutil.copy(APPS / file, root)
    shutil.copytree(APPS / "vendor", root / "vendor")
    shutil.copy(HERE / "main.php", root)
    shutil.copy(HERE / f"run-{name}.php", root / "workload.php")
    if name == "shipping":
        shutil.copy(HERE / "rates.php", root)
        manifest = root / "composer.json"
        config = json.loads(manifest.read_text())
        config["autoload"] = {"files": ["rates.php"]}
        manifest.write_text(json.dumps(config))
        coverage.check_clean(coverage.run(["composer", "dump-autoload", "-d", root,
                                          "--no-plugins", "--no-scripts", "--no-dev", "--quiet"]))
    else:
        # Keep the original declarations and line numbers. Replace top-level
        # validation with a callable returning the full result to the driver.
        file = name + ".php"
        prefix, marker, _ = (APPS / file).read_text().partition(SPLITS[name])
        if not marker:
            raise ValueError(f"{name}: fixture layout changed")
        (root / file).write_text(prefix)
    return root


def build(compiler, base, name, train, *, legacy=False, root=None):
    if root is None:
        root = project(base, name)
    entry = root / "main.php"
    profile = base / "calls.json"
    oracle = coverage.check_clean(coverage.run([*coverage.extensions(), entry, train]))
    captured = coverage.run([compiler, "profile", "--composer", entry, profile, "--", train])
    if coverage.check_clean(captured) != oracle:
        raise ValueError(f"{name}: training output changed")
    builds = {"stock": (root, [], {})}
    for mode in MODES[1:]:
        out = base / mode
        flags = [] if mode == "default" else ["--profile", profile]
        p = coverage.run([compiler, "build", "--composer", *flags, entry, out])
        if mode == "default":
            coverage.check_clean(p)
        else:
            decisions = [json.loads(line) for line in p.stderr.splitlines()]
        builds[mode] = (out / "app", [out / "native.so"], coverage.parse_build(p.stdout))
    for mode in MODES[1:]:
        expected = [(d["module"], d["line"], d["function"]) for d in decisions
                    if mode == "default" or d["emit"]]
        if list(builds[mode][2].values()) != expected:
            raise ValueError(f"{name}: inconsistent {mode} build and profile")
    if name == "shipping" and [(d["function"], d["calls"], d["reason"], d["emit"])
                               for d in decisions] != [
            (r"Shipping\domestic", 1, "observed", True),
            (r"Shipping\express", 0, "unobserved" if legacy else "unobserved_loop", not legacy)]:
        raise ValueError(f"shipping selection changed: {decisions}")
    return builds, dict(decisions=decisions, train_sha256=digest(train.encode()),
                        training_output_sha256=digest(oracle))


def command(build, value, *extra):
    root, modules, _ = build
    return [*coverage.extensions(*modules, *extra), root / "main.php", value]


def oracle_for(name, case, builds, value):
    actual = coverage.check_clean(coverage.run(command(builds["stock"], value)))
    if name == "shipping":
        weight = {"empty": 0, "short": 14, "domestic": 131584, "compare": 131584}[case]
        totals = {"domestic": weight * 3}
        if case != "domestic":
            totals["express"] = weight * 7
        expected = ("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n"
                    + json.dumps(totals, separators=(",", ":"))).encode()
    else:
        expected = coverage.check_clean(coverage.run([*coverage.extensions(), APPS / (name + ".php")]))
        if name == "psr7":
            expected = (b"404\nHTTP/1.1 206 Partial Content\r\nContent-Type: text/csv\r\n"
                        b"Content-Length: 5\r\nContent-Range: bytes 7-11/12\r\n\r\n42,3\n")
    if actual != expected:
        raise ValueError(f"{case}: wrong stock result {actual!r}")
    return actual


def preflight(name, case, builds, value, observer, oracle, count):
    results = {}
    for mode, build in builds.items():
        root, _, kernels = build
        p = coverage.run(command(build, value, observer), PHPC_TRACE="1")
        calls, events = coverage.parse_events(coverage.checked_output(p, oracle), root)
        if mode == "stock":
            stock = calls
        if calls != stock or not any(f.startswith("vendor/") for f, _, _ in calls):
            raise ValueError(f"{case}: different calls or missing vendor")
        entry = "rates.php" if name == "shipping" else name + ".php"
        rows = coverage.coverage(entry, stock, kernels, events)["functions"]
        if any(state != "native" for _, state in events):
            raise ValueError(f"{case}: unexpected fallback or replay")
        if name == "shipping":
            wanted = [r"Shipping\domestic"] + ([r"Shipping\express"] if case != "domestic" else [])
            if {r["function"]: r["calls"] for r in rows if r["file"] == entry} != dict.fromkeys(wanted, 1):
                raise ValueError(f"{case}: missing shipping calls")
            hits = Counter({kernels[i][2]: n for (i, _), n in events.items()})
            expected = [] if mode == "stock" else wanted[:len(kernels)]
            if hits != Counter(expected):
                raise ValueError(f"{case}: wrong native dispatch {hits}")
        cmd = command(build, value)
        p = coverage.run(cmd, PHPC_TRACE="1")
        if coverage.parse_events(coverage.checked_output(p, oracle), root) != (Counter(), events):
            raise ValueError(f"{case}: trace drift without observer")
        p = coverage.run([*cmd, str(count)], PHPC_TRACE="1")
        check_batch(p.stdout, oracle, count)
        batch_events = Counter({k: n * (10 + count) for k, n in events.items()})
        if coverage.parse_events(p.stderr, root) != (Counter(), batch_events):
            raise ValueError(f"{case}: batch trace drift")
        sample(cmd, oracle, count)
        results[mode] = {kernels[i][2]: n for (i, _), n in events.items()}
    return dict(input_sha256=digest(value.encode()), output_sha256=digest(oracle),
                stock_calls=sum(stock.values()), native=results)


def overflow(builds):
    value = shipment("domestic", [2**63 - 1])
    oracle = coverage.check_clean(coverage.run(command(builds["stock"], value)))
    if not oracle.startswith(b"TypeError: Shipping\\domestic():"):
        raise ValueError(f"expected a caught overflow: {oracle!r}")
    for mode in builds:
        if mode == "stock":
            continue
        p = coverage.run(command(builds[mode], value), PHPC_TRACE="1")
        if coverage.checked_output(p, oracle) != b"phpc_native_0 fallback\n":
            raise ValueError(f"{mode}: expected one overflow fallback")
    return oracle.decode()


def check_batch(data, oracle, count):
    elapsed, warmup, outputs = json.loads(data)
    if (type(elapsed) is not int or elapsed <= 0 or warmup != [oracle.decode()] * 10
            or outputs != [oracle.decode()] * count):
        raise ValueError("invalid batch time, warmup or output")
    return elapsed


def sample(cmd, oracle, count):
    start = time.perf_counter_ns()
    cold = subprocess.run(cmd, env=ENV, capture_output=True, timeout=30)
    elapsed = time.perf_counter_ns() - start
    if cold.returncode or coverage.check_clean(cold) != oracle or elapsed <= 0:
        raise ValueError(f"cold exit {cold.returncode}, stderr {cold.stderr[:200]!r} or output drift")
    warm = coverage.run([*cmd, str(count)])
    return [elapsed, check_batch(coverage.check_clean(warm), oracle, count)]


def snapshot():
    return [datetime.datetime.now(datetime.timezone.utc).isoformat(), *os.getloadavg()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    strategy = parser.add_mutually_exclusive_group()
    strategy.add_argument("--legacy", action="store_true", help="expect the original count-only policy")
    strategy.add_argument("--previous", type=Path, help="add a count-only compiler for paired shipping runs")
    parser.add_argument("--rounds", type=int)
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()
    modes = (*MODES, "previous") if args.previous else MODES
    orders = list(itertools.permutations(modes))
    if args.rounds is None:
        args.rounds = 24 if args.previous else 30
    if args.rounds <= 0 or args.rounds % len(orders) or args.count <= 0:
        parser.error(f"use a positive multiple of {len(orders)} rounds and a positive batch size")
    compiler = args.phpc.resolve()
    lock = APPS / "composer.lock"
    if coverage.packages(lock) != coverage.packages(APPS / "vendor/composer/installed.json"):
        parser.error("install the locked coverage dependencies")
    report = dict(compiler_sha256=digest(compiler.read_bytes()), lock_sha256=digest(lock.read_bytes()),
                  php=coverage.check_clean(coverage.run(["php", "-n", "-r", "echo PHP_VERSION;"])).decode(),
                  batch=args.count, plans={}, cases={}, rounds=[])
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        observer = base / "observer.so"
        coverage.compile_observer(observer)
        jobs = {}
        for name, (train, cases) in inputs().items():
            if args.previous and name != "shipping":
                continue
            builds, report["plans"][name] = build(compiler, base / name, name, train, legacy=args.legacy)
            if args.previous:
                previous = args.previous.resolve()
                report["previous_sha256"] = digest(previous.read_bytes())
                # Train separately on the same staged app. Profiles are compiler-bound.
                old = base / "previous"
                old.mkdir()
                baseline, report["plans"]["previous"] = build(
                    previous, old, name, train, legacy=True, root=builds["stock"][0])
                if baseline["default"][2] != builds["default"][2]:
                    raise ValueError("compilers disagree on default shipping candidates")
                builds["previous"] = baseline["profiled"]
                cases.update(empty=shipment("compare", []), short=shipment("compare", [2, 5, 7]))
            if name == "shipping":
                report["plans"][name]["overflow"] = overflow(builds)
            for case, value in cases.items():
                if train == value:
                    raise ValueError("training input reused")
                oracle = oracle_for(name, case, builds, value)
                report["cases"][case] = preflight(name, case, builds, value, observer, oracle, args.count)
                jobs[case] = ({m: command(b, value) for m, b in builds.items()}, oracle)
        for i in range(args.rounds):
            order = orders[i % len(orders)]
            row = dict(start=snapshot(), order=order, samples={})
            for case, (commands, oracle) in jobs.items():
                row["samples"][case] = [sample(commands[m], oracle, args.count) for m in order]
            report["rounds"].append(row)
        report["end"] = snapshot()
    rounds = report.pop("rounds")
    print(json.dumps(report, indent=2)[:-2] + ',\n  "rounds": [')
    print(",\n".join("    " + json.dumps(row) for row in rounds))
    print("  ]\n}")


if __name__ == "__main__":
    main()

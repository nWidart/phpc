"""Measure full checkout --batch processes on deterministic NDJSON streams."""
import argparse
import itertools
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from compare import EXAMPLE, SIZES, TRACE as PRICING_TRACE, carts, run, total

FUSED_TRACE = b"phpc_native_2 native\n"


def trace_for(name, count, extra_every=0):
    variant = name.rsplit("_", 1)[-1]
    if variant == "stock":
        return b""
    if variant == "pricing":
        return PRICING_TRACE.encode() * count
    if variant not in ("native", "standalone"):
        raise ValueError(f"unknown benchmark variant {name}")
    if not extra_every or extra_every > count:
        return FUSED_TRACE * count
    blocks, tail = divmod(count, extra_every)
    replay = b"phpc_native_2 fallback\n" + PRICING_TRACE.encode()
    return (FUSED_TRACE * (extra_every - 1) + replay) * blocks + FUSED_TRACE * tail


def fixture(count, extra_every=0):
    sample = json.loads(EXAMPLE.with_name("order.json").read_text())
    mixed = [order for group in zip(*(carts(lines) for lines in SIZES)) for order in group]
    orders = itertools.chain([sample], itertools.cycle(mixed))
    payload, expected = bytearray(), bytearray()
    lines = 0
    for index, order in enumerate(itertools.islice(orders, count), 1):
        # Put an ignored key last so replay happens after reading all items.
        # The cycle reuses dictionaries, so never mutate the original.
        if extra_every and index % extra_every == 0:
            order = dict(order, note="gift")
        payload.extend((json.dumps(order, separators=(",", ":")) + "\n").encode())
        expected.extend(f'{{"total_cents":{total(order)}}}\n'.encode())
        lines += len(order["items"])
    return bytes(payload), bytes(expected), lines


def launch(cmd, env, payload, expected, trace=None):
    if trace is not None:
        env = dict(env, PHPC_TRACE="1")
    start = time.perf_counter_ns()
    try:
        proc = subprocess.run(cmd, input=payload, capture_output=True, timeout=60, env=env)
    except OSError as error:
        raise ValueError(str(error)) from error
    elapsed = time.perf_counter_ns() - start
    if proc.returncode or proc.stderr != (trace or b""):
        raise ValueError(f"exit {proc.returncode}, expected {len(trace or b'')} stderr bytes "
                         f"{(trace or b'')[:100]!r}, "
                         f"got {len(proc.stderr)}: {proc.stderr[:200]!r}")
    if proc.stdout != expected:
        pairs = itertools.zip_longest(expected.splitlines(True), proc.stdout.splitlines(True))
        for index, (want, got) in enumerate(pairs, 1):
            if want != got:
                raise ValueError(f"order {index}: expected {want!r}, got {str(got)[:200]}")
    return [elapsed]


def prepare(tmp, report, source=EXAMPLE, fused=EXAMPLE):
    # End the compiler's function prefix after checkout, leaving priceOrder in PHP.
    original = source.read_text()
    marker = "\nfunction priceOrder("
    if original.count(marker) != 1:
        raise ValueError("checkout priceOrder declaration changed")
    pricing = tmp / "pricing.php"
    pricing.write_text(original.replace(marker, "\n;" + marker))

    phpc, report["cargo_build_ns"] = run.release()
    cases = {"stock": ([], source)}
    for name, script, key in (("pricing", pricing, "pricing_build_ns"), ("native", fused, "build_ns")):
        build = tmp / name
        _, report[key] = run.invoke([phpc, "build", script, build])
        if not (build / "native.so").is_file():
            raise ValueError(f"{name}: checkout compiled as Zend only")
        cases[name] = (["-d", f"extension={build / 'native.so'}"], build / "main.php")

    commands = {}
    available = run.modes()
    for mode in ("plain", "jit"):
        cmd = available[mode]
        group = report["modes"][mode] = dict(command=cmd, observed={})
        try:
            for name, (flags, _) in cases.items():
                probe = run.invoke(cmd + flags + [run.HERE / "warm.php"])[0]
                group["observed"][name] = run.check_mode(mode, json.loads(probe))
        except (ValueError, subprocess.TimeoutExpired) as error:
            group["probe_error"] = f"{name}: {error}"
            report["failed"] = True
            continue
        for name, (flags, script) in cases.items():
            commands[f"{mode}_{name}"] = cmd + flags + [script, "--batch"]
    return commands


def measure_size(commands, count, rounds, cache, report):
    extra_every = report["settings"]["extra_every"]
    payload, expected, lines = fixture(count, extra_every)
    group = report["batches"][count] = dict(input_bytes=len(payload), output_bytes=len(expected),
                                            item_lines=lines, preflight_errors={},
                                            extra_orders=count // extra_every if extra_every else 0)
    cases = {}
    for name, cmd in commands.items():
        env = os.environ.copy()
        env.pop("PHPC_TRACE", None)
        try:
            if name == "standalone":
                env["TMPDIR"] = str(cache)
                group["first_standalone_ns"] = launch(cmd, env, payload, expected)[0]
            if count == 1:
                # Older CLIs that ignore --batch would also pass a single order.
                launch(cmd, env, *fixture(2, extra_every)[:2])
            launch(cmd, env, payload, expected, trace_for(name, count, extra_every))
        except (ValueError, subprocess.TimeoutExpired) as error:
            group["preflight_errors"][name] = str(error)
            report["failed"] = True
            continue
        cases[name] = (cmd, env)

    def sample(cmd, env):
        return launch(cmd, env, payload, expected)

    rows = group["rows"] = run.measure(cases, rounds, sample, count, 1)
    report["failed"] |= any(row["failures"] for row in rows.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=20, help="launches per case (default 20)")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1, 1000, 10000],
                        help="orders per process (default 1 1000 10000)")
    parser.add_argument("--standalone", help="trusted standalone build of checkout.php")
    parser.add_argument("--extra-every", type=int, default=0, metavar="N",
                        help="append an ignored field to every Nth order to force replay (0 disables)")
    args = parser.parse_args()
    if args.extra_every < 0:
        parser.error("--extra-every must be nonnegative")
    if args.rounds < 1 or min(args.sizes) < 1 or len(set(args.sizes)) != len(args.sizes):
        parser.error("rounds and sizes must be positive and sizes distinct")

    report = dict(settings=vars(args), platform=platform.platform(), cpus=os.cpu_count(),
                  load_before=os.getloadavg(), modes={}, batches={}, failed=False)
    try:
        report["php"] = run.invoke(run.PHP + ["-v"])[0].decode().strip()
        with tempfile.TemporaryDirectory() as tmp:
            commands = prepare(Path(tmp), report)
            if args.standalone:
                executable = Path(args.standalone).resolve(strict=True)
                report["standalone_bytes"] = executable.stat().st_size
                commands["standalone"] = [executable, "--batch"]
            for count in args.sizes:
                with tempfile.TemporaryDirectory(dir=tmp) as cache:
                    measure_size(commands, count, args.rounds, cache, report)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        report.update(failed=True, error=str(error))
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())

"""Measure full checkout --batch processes on deterministic NDJSON streams."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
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

DECODE_TRACE = b"phpc_native_2 native\n"
FUSED_TRACE = b"phpc_native_3 native\n"


def trace_for(name, count, extra_every=0, escaped_extra=False):
    variant = name.rsplit("_", 1)[-1]
    if variant == "stock":
        return b""
    if variant == "pricing":
        return PRICING_TRACE.encode() * count
    if variant not in ("decoder", "native", "standalone"):
        raise ValueError(f"unknown benchmark variant {name}")
    trace = DECODE_TRACE if variant == "decoder" else FUSED_TRACE
    if not escaped_extra or not extra_every or extra_every > count:
        return trace * count
    blocks, tail = divmod(count, extra_every)
    replay = b"phpc_native_2 fallback\n" + PRICING_TRACE.encode()
    if variant != "decoder":
        replay = b"phpc_native_3 fallback\n" + replay
    return (trace * (extra_every - 1) + replay) * blocks + trace * tail


def fixture(count, extra_every=0, escaped_extra=False):
    sample = json.loads(EXAMPLE.with_name("order.json").read_text())
    mixed = [order for group in zip(*(carts(lines) for lines in SIZES)) for order in group]
    orders = itertools.chain([sample], itertools.cycle(mixed))
    note = r'"\u006eote":"gift"' if escaped_extra else '"note":"gift"'
    payload, expected = bytearray(), bytearray()
    lines = 0
    for index, order in enumerate(itertools.islice(orders, count), 1):
        record = json.dumps(order, separators=(",", ":"))
        # Only the escaped key forces replay, after all items have been read.
        if extra_every and index % extra_every == 0:
            record = record[:-1] + "," + note + "}"
        payload.extend((record + "\n").encode())
        expected.extend(f'{{"total_cents":{total(order)}}}\n'.encode())
        lines += len(order["items"])
    return bytes(payload), bytes(expected), lines


@dataclass
class BulkPipe:
    """Feed large writes while subprocess.run drains both output pipes."""
    payload: bytes

    def send(self, fd):
        with os.fdopen(fd, "wb", buffering=0) as writer:
            view = memoryview(self.payload)
            while view:
                written = writer.write(view[:65536])
                if not written:
                    raise OSError("pipe writer made no progress")
                view = view[written:]

    @contextmanager
    def open(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            reader, writer = os.pipe()
            # Close our read end before joining, even if the child exits early.
            with os.fdopen(reader, "rb") as stream:
                sent = pool.submit(self.send, writer)
                yield stream
            sent.result()


def stage_input(mode, path, payload):
    if mode == "bulk":
        return BulkPipe(payload)
    if mode == "pipe":
        return payload
    path.write_bytes(payload)
    return path


def launch(cmd, env, payload, expected, trace=None):
    if trace is not None:
        env = dict(env, PHPC_TRACE="1")
    try:
        # Every launch starts at byte zero, with file setup outside the timer.
        stream = nullcontext()
        if isinstance(payload, Path):
            stream = payload.open("rb")
        elif isinstance(payload, BulkPipe):
            stream = payload.open()
        # Include the producer thread and pipe setup in bulk mode.
        start = time.perf_counter_ns()
        with stream as stdin:
            proc = subprocess.run(cmd, stdin=stdin, input=payload if stdin is None else None,
                                  capture_output=True, timeout=60, env=env)
        elapsed = time.perf_counter_ns() - start
    except OSError as error:
        raise ValueError(str(error)) from error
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


def prepare(tmp, report, source=EXAMPLE, decoder=EXAMPLE, fused=EXAMPLE):
    phpc, report["cargo_build_ns"] = run.release()
    cases = {"stock": ([], source)}
    # Empty statements end the compiler's eligible prefix between functions.
    for name, script, stop in (("pricing", source, "priceOrder"),
                               ("decoder", decoder, "orderResponse"),
                               ("native", fused, None)):
        if stop:
            original = script.read_text()
            marker = f"\nfunction {stop}("
            if original.count(marker) != 1:
                raise ValueError(f"checkout {stop} declaration changed")
            script = tmp / f"stop-{name}.php"
            script.write_text(original.replace(marker, "\n;" + marker))
        build = tmp / name
        key = "build_ns" if name == "native" else f"{name}_build_ns"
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


def measure_size(commands, count, rounds, tmp, report):
    settings = report["settings"]
    extra_every = settings["extra_every"]
    escaped_extra = settings["escaped_extra"]
    payload, expected, lines = fixture(count, extra_every, escaped_extra)
    group = report["batches"][count] = dict(input_bytes=len(payload), output_bytes=len(expected),
                                            item_lines=lines, preflight_errors={},
                                            extra_orders=count // extra_every if extra_every else 0)
    payload = stage_input(settings["input"], tmp / "orders.ndjson", payload)
    if count == 1:
        # Older CLIs that ignore --batch would also pass a single order.
        probe, probe_expected, _ = fixture(2, extra_every, escaped_extra)
        probe = stage_input(settings["input"], tmp / "probe.ndjson", probe)
    cases = {}
    for name, cmd in commands.items():
        env = os.environ.copy()
        env.pop("PHPC_TRACE", None)
        try:
            if name.endswith("standalone"):
                cache = tmp / "cache"
                env["TMPDIR"] = str(cache)
                # The two modes share one runtime cache for this size.
                if not cache.exists():
                    cache.mkdir()
                    group["first_standalone_ns"] = launch(cmd, env, payload, expected)[0]
            if count == 1:
                launch(cmd, env, probe, probe_expected)
            launch(cmd, env, payload, expected, trace_for(name, count, extra_every, escaped_extra))
        except (ValueError, subprocess.TimeoutExpired) as error:
            group["preflight_errors"][name] = str(error)
            report["failed"] = True
            continue
        cases[name] = (cmd, env)

    def sample(cmd, env):
        return launch(cmd, env, payload, expected)

    rows = group["rows"] = run.measure(cases, rounds, sample, count, 1)
    report["failed"] |= any(row["failures"] for row in rows.values())


def input_argument(parser):
    parser.add_argument("--input", choices=["pipe", "bulk", "file"], default="pipe",
                        help="feed stdin via subprocess.run (default), a 64 KiB pipe writer "
                             "or a prewritten file")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=20, help="launches per case (default 20)")
    parser.add_argument("--sizes", type=int, nargs="+", default=[1, 1000, 10000],
                        help="orders per process (default 1 1000 10000)")
    parser.add_argument("--standalone", help="trusted standalone build of checkout.php")
    input_argument(parser)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--buffered", action="store_true", help="request 64 KiB output blocks")
    output.add_argument("--compare-output", action="store_true",
                        help="alternate immediate and buffered runs in the same comparison")
    parser.add_argument("--baseline", help="trusted pre-encoder reusable build (immediate only)")
    parser.add_argument("--extra-every", type=int, default=0, metavar="N",
                        help="append an ignored field to every Nth order (0 disables)")
    parser.add_argument("--escaped-extra", action="store_true",
                        help="escape the ignored key to force late replay")
    args = parser.parse_args()
    if args.baseline and args.buffered:
        parser.error("--baseline needs immediate output or --compare-output")
    if args.extra_every < 0:
        parser.error("--extra-every must be nonnegative")
    if args.escaped_extra and not args.extra_every:
        parser.error("--escaped-extra requires positive --extra-every")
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
            if args.buffered:
                commands = {name: cmd + ["--buffered"] for name, cmd in commands.items()}
            elif args.compare_output:
                commands = {prefix + name: cmd + flags for name, cmd in commands.items()
                            for prefix, flags in (("", []), ("buffered_", ["--buffered"]))}
            if args.baseline:
                previous = Path(args.baseline).resolve(strict=True)
                commands["previous_decoder"] = report["modes"]["plain"]["command"] + [
                    "-d", f"extension={previous / 'native.so'}", previous / "main.php", "--batch"]
            for count in args.sizes:
                with tempfile.TemporaryDirectory(dir=tmp) as work:
                    measure_size(commands, count, args.rounds, Path(work), report)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        report.update(failed=True, error=str(error))
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, indent=2))
    return int(report["failed"])


if __name__ == "__main__":
    sys.exit(main())

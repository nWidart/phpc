"""Measure generated helper intervals in disposable builds of the coverage fixtures."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from measure import APPS, ENTRIES, TRACE, extensions, packages, parse_build

HANDLER = re.compile(r'^PHP_FUNCTION\(phpc_native_([0-9]+)\) \{', re.M)
REPLAY = re.compile(r'if \(trace_enabled\) fprintf\(stderr, "phpc_native_\d+ replay\\n"\);')
TABLE = 'static const zend_function_entry functions[] = {'
PROBES = """
    PHP_FE(phpc_timing_start, probe_args)
    PHP_FE(phpc_timing_stop, probe_args)
"""
ENTRY = 'require $argv[1];'
TIMED = f'phpc_timing_start(); {ENTRY} phpc_timing_stop();'


class DiagnosticError(ValueError):
    """Only fixed messages, fixture labels and numeric status codes are safe to print."""


def instrument(source, count):
    if HANDLER.findall(source) != list(map(str, range(count))) or source.count(TABLE) != 1:
        raise DiagnosticError("unexpected generated helper layout")
    body = HANDLER.sub(r'TIMED_HELPER(\1) {', source)
    # A skipped decoder and a failed attempt both return NULL.
    body = REPLAY.sub('*replayed = true;', body)
    if ' replay\\n' in body:
        raise DiagnosticError("unrecognized replay marker")
    return (f'#define HELPER_COUNT {count}\n#include "probe.h"\n'
            + body.replace(TABLE, TABLE + PROBES))


def run(command, *, trace=False, oracle=None, diagnostic=False, **options):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PHPC_")}
    if trace:
        env["PHPC_TRACE"] = "1"
    result = subprocess.run(command, env={**env, **options}, capture_output=True, timeout=120)
    if result.returncode:
        raise DiagnosticError(f"child exited {result.returncode}")
    if oracle is not None and result.stdout != oracle:
        raise DiagnosticError("stock stdout mismatch")
    if trace or diagnostic:
        return result.stderr
    if result.stderr:
        raise DiagnosticError("unexpected diagnostics")
    return result.stdout


def compile_probe(out, count):
    source = out / "timed.c"
    source.write_text(instrument((out / "native.c").read_text(), count))
    flags = shlex.split(run(["php-config", "--includes"]).decode())
    link = ["-bundle", "-undefined", "dynamic_lookup"] if sys.platform == "darwin" else ["-shared"]
    module = out / "timed.so"
    run(["cc", "-O2", "-fPIC", *flags, *link, "-I", HERE, source, "-o", module])
    return module


def dispatch(data, count):
    events = Counter()
    for line in data.decode("ascii").splitlines():
        match = TRACE.fullmatch(line)
        if not match or int(match[1]) >= count:
            raise DiagnosticError("unexpected trace or unknown helper")
        events[int(match[1]), match[2]] += 1
    return events


def numbers(line, kind, size):
    fields = line.split(b" ")
    if len(fields) != size + 1 or fields[0] != kind or not all(n.isdigit() for n in fields[1:]):
        raise DiagnosticError("invalid timing record")
    return list(map(int, fields[1:]))


def report(data, count, events):
    lines = data.splitlines()
    if len(lines) != count + 1:
        raise DiagnosticError("missing or extra timing records")
    window, samples, empty, batch = numbers(lines[0], b"window", 4)
    if not window or samples != 10000 or not batch or empty > batch:
        raise DiagnosticError("invalid measurement window or calibration")
    rows = []
    for i, line in enumerate(lines[1:]):
        index, native, native_ns, fallback, fallback_ns, replay = numbers(line, b"helper", 6)
        expected = tuple(events[i, status] for status in ("native", "fallback", "replay"))
        if index != i or (native, fallback, replay) != expected:
            raise DiagnosticError("helper dispatch mismatch")
        if (native_ns and not native) or (fallback_ns and not fallback):
            raise DiagnosticError("time without an attempt")
        rows.append(dict(id=i, native=native, native_ns=native_ns, fallback=fallback,
                         fallback_ns=fallback_ns, replay=replay))
    totals = {key: sum(row[key] for row in rows)
              for key in ("native", "native_ns", "fallback", "fallback_ns", "replay")}
    remainder = window - totals["native_ns"] - totals["fallback_ns"]
    if remainder < 0:
        raise DiagnosticError("helper intervals exceed measurement window")
    return dict(window_ns=window, remainder_ns=remainder, **totals,
                native_share=totals["native_ns"] / window,
                fallback_share=totals["fallback_ns"] / window,
                calibration=dict(samples=samples, empty_mean_ns=empty / samples,
                                 pair_loop_mean_ns=batch / samples), helpers=rows)


def check_control(entry, mode, count, events):
    if entry == "zero.php" and count:
        raise DiagnosticError("zero control selected helpers")
    if entry == "loop.php" and (count != 1 or events != {(0, "native"): 1}):
        raise DiagnosticError("expected one native loop")
    if entry == "control.php":
        double = int(mode == "default")
        expected = {(double, "native"): 1, (double, "fallback"): 1}
        if double:
            expected[0, "native"] = 1
        if count != double + 1 or events != expected:
            raise DiagnosticError("tiny or overflow control changed")
    if entry == "replay.php" and events != {(3, "native"): 1, (3, "fallback"): 1,
                                             (2, "replay"): 1}:
        raise DiagnosticError("decoder replay control changed")


def measure(compiler, source, out, mode, oracle):
    # "default" names the full selection, which needs PHPC_COST_MODEL=0 since #353.
    options = {"PHPC_COST_MODEL": "1" if mode == "cost_model" else "0"}
    log = run([compiler, "build", "--composer", source, out], **options)
    count = len(parse_build(log))
    entry = out / "app" / source.name
    normal = [*extensions(out / "native.so"), "-r", ENTRY, "--", entry]
    run(normal, oracle=oracle)
    events = dispatch(run(normal, trace=True, oracle=oracle), count)
    check_control(source.name, mode, count, events)
    module = compile_probe(out, count)
    data = run([*extensions(module), "-r", TIMED, "--", entry], diagnostic=True, oracle=oracle)
    return report(data, count, events)


def fixtures(base):
    src = base / "fixtures"
    shutil.copytree(APPS, src)
    for name in ("loop.php", "zero.php"):
        shutil.copyfile(HERE / name, src / name)
    # Use the same decoder and response wrapper as the compiler's replay tests.
    checkout = (ROOT / "examples/checkout/checkout.php").read_text()
    pricing, marker, _ = checkout.partition("const MAX_RECORD_BYTES")
    if not marker:
        raise DiagnosticError("checkout fixture changed")
    (src / "replay.php").write_text(pricing + """
echo orderResponse('{"items":[{"unit_cents":5000,"quantity":1}]}');
try { orderResponse('{'); } catch (JsonException $error) { echo $error->getMessage(); }
""")
    return src


def matrix(compiler):
    lock = APPS / "composer.lock"
    installed = APPS / "vendor/composer/installed.json"
    if not installed.is_file() or packages(lock) != packages(installed):
        raise DiagnosticError("install the locked coverage dependencies")
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        src = fixtures(base)
        for entry in ("loop.php", "zero.php", "control.php", "replay.php", *ENTRIES):
            mode = "stock"
            try:
                oracle = run([*extensions(), "-r", ENTRY, "--", src / entry])
                results[entry] = {}
                for mode in ("default", "cost_model"):
                    results[entry][mode] = measure(compiler, src / entry, base / (mode + entry),
                                                   mode, oracle)
            except DiagnosticError as error:
                raise DiagnosticError(f"{entry} ({mode}) {error}") from None
    return dict(php=run([*extensions(), "-r", "echo PHP_VERSION;"]).decode(),
                compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest(),
                lock_sha256=hashlib.sha256(lock.read_bytes()).hexdigest(), diagnostics=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=ROOT / "target/release/phpc")
    args = parser.parse_args()
    try:
        print(json.dumps(matrix(args.phpc.resolve()), indent=2))
    except DiagnosticError as error:
        sys.exit(f"Timing diagnostic failed. {error}")
    except (OSError, ValueError, subprocess.SubprocessError, KeyError, TypeError) as error:
        # Never pass child output, paths, or exception payloads through to the CLI.
        sys.exit(f"Timing diagnostic failed ({type(error).__name__}). Check setup and fixture parity.")

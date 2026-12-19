"""Attribute one synchronous CLI entry to observed native attempts and residual time."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from timing import diagnose as probe

COMPILER = probe.ROOT / "target/release/phpc"
BATCH = ("arithmetic.php", "dynamic.php")
ENTRIES = (*BATCH, "loop.php", "zero.php", "control.php", "replay.php", *probe.ENTRIES)
MODES = ("default", "cost_model")
ITERATIONS = 257  # Cross the 8-bit wrap in both versions of batch().
Error = probe.DiagnosticError


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fixtures(base):
    src = probe.fixtures(base)
    for name in BATCH:
        shutil.copyfile(probe.ROOT / "benchmarks" / name, src / name)
    # Keep a clean checkout usable with a populated Composer cache.
    if not (src / "vendor").exists():
        probe.run(["composer", "install", "--working-dir", src, "--quiet", "--prefer-dist",
                   "--no-dev", "--no-plugins", "--no-scripts", "--no-interaction"],
                  COMPOSER_DISABLE_NETWORK="1", COMPOSER_VENDOR_DIR=str(src / "vendor"))
    lock = src / "composer.lock"
    installed = src / "vendor/composer/installed.json"
    if not installed.is_file() or probe.packages(lock) != probe.packages(installed):
        raise Error("install the locked coverage dependencies")
    return src


def expected(entry, mode):
    """Pin ordered build symbols and independent, ordered trace expectations."""
    default = mode == "default"
    first = b"phpc_native_0 native\n"
    second = b"phpc_native_1 native\n"
    silent = ([], b"")
    if entry == "arithmetic.php":
        if default:
            return ["add", "multiply", "batch"], b"phpc_native_2 native\n"
        return ["batch"], first
    if entry == "dynamic.php" and default:
        return ["{closure}@7:108", "{closure}@8:173"], (second + first) * ITERATIONS
    if entry == "loop.php":
        return ["sumRange"], first
    if entry == "control.php":
        if default:
            return ["increment", "doublePositive"], first + second + b"phpc_native_1 fallback\n"
        return ["doublePositive"], first + b"phpc_native_0 fallback\n"
    if entry == "replay.php":
        return (["lineTotal", "checkout", "priceOrder", "orderResponse"],
                b"phpc_native_3 native\nphpc_native_3 fallback\nphpc_native_2 replay\n")
    if entry == "monolog.php":
        return ["importedRows"], first * 2
    if entry == "psr7.php" and default:
        return ["remainingBytes"], first
    if entry == "targets.php" and default:
        return ["RequestLimits::remaining", "{closure}@18:310"], (first + second) * 3
    if entry in ("zero.php", "php-parser.php", "dynamic.php", "psr7.php", "targets.php"):
        return silent
    raise Error("no dispatch contract")


def verify(entry, mode, kernels, trace):
    names, sequence = expected(entry, mode)
    if [(file, name) for file, _, name in kernels.values()] != [(entry, name) for name in names]:
        raise Error("unexpected helper selection")
    if trace != sequence:
        raise Error("unexpected dispatch sequence")
    return probe.dispatch(trace, len(kernels))


def account(data, count, events, normal_ns, observed_ns):
    report = probe.report(data, count, events)
    window = report["window_ns"]
    if normal_ns <= 0 or observed_ns < window:
        raise Error("invalid process wall time")
    # The probe calls a failed native attempt 'fallback'. Its clock stops
    # before the wrapper resumes PHP. Never assign these ns to the PHP body.
    helpers = [
        dict(id=row["id"], native_calls=row["native"], native_ns=row["native_ns"],
             failed_attempts=row["fallback"], failed_attempt_ns=row["fallback_ns"],
             replays=row["replay"])
        for row in report["helpers"]
    ]
    return dict(
        uninstrumented_wall_ns=normal_ns, instrumented_wall_ns=observed_ns,
        observer_delta_ns=observed_ns - normal_ns, calibration=report["calibration"],
        outside_window_ns=observed_ns - window, window_ns=window,
        native_ns=report["native_ns"], native_share=report["native_share"],
        failed_attempt_ns=report["fallback_ns"], failed_attempt_share=report["fallback_share"],
        remainder_ns=report["remainder_ns"], remainder_share=report["remainder_ns"] / window,
        native_calls=report["native"], failed_attempts=report["fallback"], replays=report["replay"],
        guard_only_ns=None, php_fallback_ns=None, helpers=helpers,
    )


def pair(normal, timed, oracle, count, events, probe_first):
    # The trace preflight is never part of either wall sample.
    walls = {}
    for observed in (probe_first, not probe_first):
        cmd = timed if observed else normal
        start = perf_counter_ns()
        result = probe.run(cmd, diagnostic=observed, oracle=oracle)
        walls[observed] = perf_counter_ns() - start
        if observed:
            data = result
    return dict(probe_first=probe_first, **account(data, count, events, walls[False], walls[True]))


def measure(compiler, source, out, mode, body, oracle, rounds):
    # "default" names the full selection, which needs PHPC_COST_MODEL=0 since #353.
    options = {"PHPC_COST_MODEL": "1" if mode == "cost_model" else "0"}
    kernels = probe.parse_build(probe.run([compiler, "build", "--composer", source, out], **options))
    entry = out / "app" / source.name
    normal = [*probe.extensions(out / "native.so"), "-r", body, "--", entry]
    trace = probe.run(normal, trace=True, oracle=oracle)
    events = verify(source.name, mode, kernels, trace)
    module = probe.compile_probe(out, len(kernels))
    script = f"phpc_timing_start(); {body} phpc_timing_stop();"
    timed = [*probe.extensions(module), "-r", script, "--", entry]
    samples = [pair(normal, timed, oracle, len(kernels), events, bool(i % 2))
               for i in range(rounds)]
    return dict(policy=mode, symbols=[name for _, _, name in kernels.values()],
                trace_sha256=digest(trace), samples=samples)


def stock(source):
    body = probe.ENTRY
    if source.name in BATCH:
        body += f' echo batch({ITERATIONS}), "\\n";'
    oracle = probe.run([*probe.extensions(), "-r", body, "--", source])
    if not oracle:
        raise Error("missing stock output")
    if source.name in BATCH:
        checksum = sum(3 * (i & 255) for i in range(1, ITERATIONS + 1))
        if oracle != f"{checksum}\n".encode():
            raise Error("batch checksum mismatch")
    if source.name in ("loop.php", "zero.php") and oracle != b"ok\n":
        raise Error("missing control output")
    if source.name == "control.php" and oracle != (
        b"doublePositive(): Return value must be of type int, float returned\n"
    ):
        raise Error("missing overflow error")
    if source.name == "replay.php" and oracle != b'{"total_cents":5000}\nSyntax error':
        raise Error("missing checkout response or decoding error")
    return body, oracle


def matrix(compiler, rounds):
    if rounds < 1:
        raise Error("rounds must be positive")
    cases = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        src = fixtures(base)
        for entry in ENTRIES:
            source = src / entry
            mode = "stock"
            try:
                body, oracle = stock(source)
                builds = []
                for mode in MODES:
                    builds.append(measure(compiler, source, base / (mode + entry), mode,
                                          body, oracle, rounds))
                cases.append(dict(entry=entry, source_sha256=digest(source.read_bytes()),
                                  stdout_sha256=digest(oracle), builds=builds))
            except Error as error:
                raise Error(f"{entry} ({mode}) {error}") from None
        php = probe.run([*probe.extensions(), "-r", "echo PHP_VERSION;"]).decode()
        return dict(schema_version=1, php=php,
                    compiler_sha256=digest(compiler.read_bytes()),
                    lock_sha256=digest((src / "composer.lock").read_bytes()),
                    rounds=rounds, batch_iterations=ITERATIONS, cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=COMPILER)
    parser.add_argument("--rounds", type=int, default=1, help="pairs per build, alternating order")
    args = parser.parse_args()
    try:
        print(json.dumps(matrix(args.phpc.resolve(), args.rounds), indent=2))
    except Error as error:
        sys.exit(f"Attribution failed. {error}")
    except (OSError, ValueError, subprocess.SubprocessError, KeyError, TypeError) as error:
        sys.exit(f"Attribution failed ({type(error).__name__}). Check toolchain and fixtures.")

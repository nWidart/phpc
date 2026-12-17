"""Measure full checkout processes against a trusted standalone build."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from compare import EXAMPLE, TRACE, carts, run, total


def benchmark(executable, tmp):
    order = list(carts(64))[3]
    payload = json.dumps(order).encode()
    expected = f'{{"total_cents":{total(order)}}}\n'.encode()
    env = dict(os.environ, TMPDIR=tmp)
    env.pop("PHPC_TRACE", None)
    cases = {"stock": (["php", "-n", EXAMPLE],), "standalone": ([executable],)}

    def launch(cmd, trace=False):
        settings = dict(env, PHPC_TRACE="1") if trace else env
        start = time.perf_counter_ns()
        proc = subprocess.run(cmd, input=payload, capture_output=True, timeout=60, env=settings)
        elapsed = time.perf_counter_ns() - start
        if proc.returncode or proc.stdout != expected or proc.stderr != (TRACE.encode() if trace else b""):
            raise ValueError(f"{cmd}: {proc.returncode}, {proc.stdout[:200]!r}, {proc.stderr[:200]!r}")
        return [elapsed]

    report = dict(load_before=os.getloadavg(), input_bytes=len(payload), expected_cents=total(order),
                  php=run.invoke(run.PHP + ["-v"])[0].decode().strip(),
                  executable_bytes=executable.stat().st_size)
    # Empty private cache for the first launch, then a preflight per variant.
    report["first_standalone_ns"] = launch([executable])[0]
    launch(*cases["stock"])
    launch([executable], trace=True)
    rows = run.measure(cases, 20, launch, 1, 1)
    report.update(rows=rows, load_after=os.getloadavg(),
                  failed=any(row["failures"] for row in rows.values()))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        result = benchmark(parser.parse_args().executable.resolve(strict=True), tmp)
    print(json.dumps(result, indent=2))
    sys.exit(int(result["failed"]))

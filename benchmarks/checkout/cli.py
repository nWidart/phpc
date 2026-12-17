"""Measure full checkout processes against a trusted standalone build."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import batch
from compare import EXAMPLE, carts, run, total


def benchmark(executable, tmp):
    order = list(carts(64))[3]
    payload = json.dumps(order).encode()
    expected = f'{{"total_cents":{total(order)}}}\n'.encode()
    env = dict(os.environ, TMPDIR=tmp)
    env.pop("PHPC_TRACE", None)
    cases = {"stock": (["php", "-n", EXAMPLE],), "standalone": ([executable],)}

    def launch(cmd, trace=None):
        return batch.launch(cmd, env, payload, expected, trace)

    report = dict(load_before=os.getloadavg(), input_bytes=len(payload), expected_cents=total(order),
                  php=run.invoke(run.PHP + ["-v"])[0].decode().strip(),
                  executable_bytes=executable.stat().st_size)
    # Empty private cache for the first launch, then a preflight per variant.
    try:
        report["first_standalone_ns"] = launch([executable])[0]
        launch(*cases["stock"], trace=b"")
        launch([executable], trace=batch.FUSED_TRACE)
    except (ValueError, subprocess.TimeoutExpired) as error:
        return dict(report, failed=True, preflight_error=str(error))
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

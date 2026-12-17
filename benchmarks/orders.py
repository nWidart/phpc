"""Measure whole-function dispatch as the number of order lines increases."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
import run

CALLS = 20_000
SIZES = [0, 1, 2, 4, 8, 16, 64]


def prepare(tmp):
    # Keep the example's two declarations. Replace its CLI demonstration with
    # a shared PHP driver behind a statement that ends native recognition.
    example = (run.HERE.parent / "examples/loops.php").read_text()
    prefix, marker, _ = example.partition("$lines = (int)")
    if not marker:
        raise ValueError("order demo changed")
    source = tmp / "orders.php"
    source.write_text(prefix + f""";
function batch(int $lines): int {{
    $checksum = 0;
    for ($call = 0; $call < {CALLS}; ++$call) {{
        $checksum += orderTotal($lines, 125, 10);
    }}
    return $checksum;
}}
""")
    phpc, _ = run.release()
    build = tmp / "build"
    run.invoke([phpc, "build", source, build])
    return {"stock": ([], source),
            "native": (["-d", f"extension={build / 'native.so'}"], build / "main.php")}


def benchmark(tmp, mode):
    cmd = run.modes()[mode]
    cases = prepare(tmp)
    report = dict(mode=mode, php=run.invoke(run.PHP + ["-v"])[0].decode().strip(),
                  calls_per_sample=CALLS, load_before=os.getloadavg(), rows={}, failed=False)
    for lines in SIZES:
        expected = CALLS * sum((1 + i % 8) * 125 + 10 for i in range(lines))
        for name, (flags, script) in cases.items():
            trace = "phpc_native_1 native\n" * CALLS if name == "native" else ""
            run.warm(cmd + flags, script, mode, lines, 0, 1, trace, expected=expected)

        def sample(flags, script):
            return run.warm(cmd + flags, script, mode, lines, 3, 10, expected=expected)

        rows = run.measure(cases, 2, sample, CALLS, 10)
        report["rows"][lines] = rows
        report["failed"] |= any(row["failures"] for row in rows.values())
    report["load_after"] = os.getloadavg()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["plain", "opcache", "jit"], default="plain")
    with tempfile.TemporaryDirectory() as tmp:
        result = benchmark(Path(tmp), parser.parse_args().mode)
    print(json.dumps(result, indent=2))
    sys.exit(int(result["failed"]))

"""Measure live Zend function checks per dispatch against an unlinked native loop."""
import argparse
import hashlib
import json
import math
import os
import platform
from pathlib import Path
import statistics
import subprocess
import tempfile


DEPTHS = [0, 1, 2, 4, 8]
SIZES = [0, 1, 64]
NS = r"Application\Pricing\Rules"
ROOT = Path(__file__).resolve().parents[1]
HEADER = "<?php declare(strict_types=1);\n"
DRIVER = r"""
[$entry, $calls, $order] = $argv;
$depths = explode(',', $order);
$result = [];
foreach ([0, 1, 64] as $size) {
    $items = array_fill(0, $size, 283);
    foreach ($depths as $depth) {
        $fn = 'total'.$depth;
        if ($calls > 1) {
            for ($i = 0; $i < 2000; ++$i) { $fn($items); }
        }
        $checksum = 0;
        $start = hrtime(true);
        for ($i = 0; $i < $calls; ++$i) { $checksum += $fn($items); }
        $result[] = [$size, (int)$depth, hrtime(true) - $start, $checksum];
    }
}
echo json_encode($result, JSON_THROW_ON_ERROR);
"""


def helper(i):
    return f"\\{NS}\\adjust{i}"


def generate(directory):
    # Every linked layer forwards its argument. Only the leaf does work.
    entry = HEADER
    for depth in DEPTHS:
        expr = f"{helper(depth)}($x)" if depth else "($x & 255)"
        entry += f"""function total{depth}(array $items): int {{
    $total = 0;
    foreach ($items as $x) {{ $total += {expr}; }}
    return $total;
}}
"""
    modules = []
    for i in range(1, max(DEPTHS) + 1):
        value = f"{helper(i-1)}($x)" if i > 1 else "$x & 255"
        file = f"layer{i}.php"
        modules.append(file)
        (directory / file).write_text(
            HEADER + f"namespace {NS};\nfunction adjust{i}(int $x): int {{ return {value}; }}\n"
        )
        entry += f"require __DIR__.'/{file}';\n"
    (directory / "main.php").write_text(entry + DRIVER)
    return modules


def run(cmd, directory, **variables):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PHPC_")}
    p = subprocess.run(cmd, cwd=directory, env={**env, **variables}, text=True,
                       capture_output=True, timeout=60)
    if p.returncode:
        raise RuntimeError(f"{cmd} exited {p.returncode}: {p.stderr[:500]}")
    return p


def build(phpc, target, directory, modules):
    p = run([phpc, "pack", "main.php", target, *modules], directory, PHPC_ANALYSIS="1")
    reports = [json.loads(row) for row in p.stderr.splitlines()]
    for index, depth in enumerate(DEPTHS):
        row = reports[index]
        effects = row["effects"]
        expected = [helper(i).lower()[1:] for i in range(1, depth + 1)]
        if (row["kernel"] != index or row["function"] != f"total{depth}"
                or effects["linked_depth"] != depth or effects["bindings"] != expected
                or row["checked"] or row["proven"] != reports[0]["proven"]):
            raise ValueError(f"unmatched arithmetic or bindings at depth {depth}: {row}")
    return [phpc, "exec", target]


def sample(directory, command, calls, order, trace=False):
    p = run([*command, str(calls), ",".join(map(str, order))], directory,
            **({"PHPC_TRACE": "1"} if trace else {}))
    expected = "".join(f"phpc_native_{DEPTHS.index(d)} native\n" for d in order) if trace else ""
    if p.stderr != expected * len(SIZES):
        raise ValueError(f"unexpected diagnostics or dispatch: {p.stderr[:400]}")
    rows = json.loads(p.stdout)
    if [(s, d) for s, d, _, _ in rows] != [(s, d) for s in SIZES for d in order]:
        raise ValueError("missing or reordered measurements")
    if any(total != 27 * size * calls or elapsed <= 0 for size, _, elapsed, total in rows):
        raise ValueError("invalid checksum or elapsed time")
    return {(s, d): duration / calls for s, d, duration, _ in rows}


def stats(samples):
    return dict(median=statistics.median(samples),
                p95=sorted(samples)[math.ceil(.95 * len(samples)) - 1],
                maximum=max(samples), raw=samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=ROOT / "target/release/phpc")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--calls", type=int, default=100_000)
    args = parser.parse_args()
    if args.rounds < 1 or args.calls < 2:
        parser.error("need positive rounds and at least two calls")
    compilers = {"current": args.phpc.resolve()}
    if args.reference:
        compilers["reference"] = args.reference.resolve()
    runs = {label: [] for label in compilers}
    output = dict(host=platform.platform(), logical_cpus=os.cpu_count(),
                  php=run(["php", "-n", "-r", "echo PHP_VERSION;"], ROOT).stdout,
                  compilers={k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in compilers.items()},
                  calls=args.calls, rounds=args.rounds, load_before=os.getloadavg(), rows=[])
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        modules = generate(directory)
        sample(directory, ["php", "-n", "main.php"], 1, DEPTHS)
        commands = {k: build(v, k, directory, modules) for k, v in compilers.items()}
        for cmd in commands.values():
            sample(directory, cmd, 1, DEPTHS, trace=True)
        for i in range(args.rounds):
            shift = (i // 2) % len(DEPTHS)
            order = DEPTHS[shift:] + DEPTHS[:shift]
            if i % 2:
                order.reverse()
            for label in (reversed(commands) if i % 2 else commands):
                runs[label].append(sample(directory, commands[label], args.calls, order))
    # Any failed launch, trace or checksum aborts before producing a report.
    output["failures"] = 0
    output["load_after"] = os.getloadavg()
    for size in SIZES:
        for depth in DEPTHS:
            row = dict(items=size, depth=depth)
            for label, rounds in runs.items():
                absolute = [r[size, depth] for r in rounds]
                cost = [r[size, depth] - r[size, 0] for r in rounds]
                row[label] = dict(ns_per_call=stats(absolute), paired_guard_ns=stats(cost))
            if args.reference:
                savings = [a-b for a, b in zip(row["reference"]["ns_per_call"]["raw"],
                                              row["current"]["ns_per_call"]["raw"])]
                row.update(paired_saved_ns=stats(savings), wins=sum(v>0 for v in savings))
            output["rows"].append(row)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()

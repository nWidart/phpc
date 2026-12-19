"""Profile first and repeat invocations of the three locked Composer workloads."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import tempfile

from measure import APPS, check_clean, compile_observer, extensions, observe, run

START = {"monolog.php": "$stream = fopen(", "php-parser.php": "$actions = publicActions(",
         "psr7.php": "$exports = ["}


def stats(values):
    return dict(median=statistics.median(values), p95=sorted(values)[math.ceil(.95 * len(values)) - 1],
                maximum=max(values), samples=values)


def parse(data, root, count, expected):
    seen = Counter()
    calls = [defaultdict(Counter) for _ in range(count)]
    totals = [0] * count
    for line in data.decode().splitlines():
        index, kind, file, number, name, elapsed, own = line.split("\t")
        file = Path(file).relative_to(root).as_posix()
        seen[file, int(number), name] += 1
        i = int(index) - 1
        if not (-1 <= i < count and 0 <= int(own) <= int(elapsed)):
            raise ValueError(line)
        if i == -1:
            continue
        if name == "phpcProfileIteration":
            if totals[i]:
                raise ValueError("duplicate invocation")
            totals[i] = int(elapsed)
        item = calls[i][file, int(number), kind, name]
        item.update(calls=1, inclusive_ns=int(elapsed), self_ns=int(own))
    if seen != expected:
        raise ValueError("call counts differ from the untimed observer")
    for duration, rows in zip(totals, calls):
        if not duration or sum(r["self_ns"] for r in rows.values()) != duration:
            raise ValueError("incomplete or overlapping frames")
        if not any(k[0].startswith("vendor/") for k in rows):
            raise ValueError("missing vendor calls")
    return calls, totals


def summarize(rounds, warm):
    rows = []
    slices = [r[1:] if warm else r[:1] for r in rounds]
    for key in sorted({k for batch in slices for step in batch for k in step}):
        file, line, kind, name = key
        if not file.startswith("vendor/"):
            continue
        row = dict(file=file, line=line, kind=kind, name=name)
        for metric in ("calls", "self_ns", "inclusive_ns"):
            row[metric] = stats([sum(step.get(key, {}).get(metric, 0) for step in batch)/len(batch)
                                 for batch in slices])
        rows.append(row)
    return sorted(rows, key=lambda row: -row["self_ns"]["median"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--repeats", type=int, default=20)
    opt = parser.parse_args()
    if not (1 <= opt.repeats <= 64 and opt.rounds > 0):
        parser.error("use 1–64 repeats and a positive round count")
    result = dict(lock_sha256=hashlib.sha256((APPS / "composer.lock").read_bytes()).hexdigest(),
                  rounds=opt.rounds, repeats=opt.repeats, load_before=os.getloadavg(),
                  php=check_clean(run(["php", "-n", "-r", "echo PHP_VERSION;"])).decode(), apps={})
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        shutil.copytree(APPS / "vendor", root / "vendor")
        observer = root / "profile.so"
        compile_observer(observer, Path(__file__).with_name("profile.c"))
        counter = root / "counter.so"
        compile_observer(counter)
        for entry, marker in START.items():
            source = (APPS / entry).read_text()
            if source.count(marker) != 1:
                raise ValueError(f"{entry}: workload changed")
            head, body = source.split(marker)
            path = root / entry
            count = 1 + opt.repeats
            path.write_text(head + "function phpcProfileIteration(): void {\n" + marker + body
                            + f"\n}}\nfor ($i=0; $i<{count}; ++$i) phpcProfileIteration();\n")
            oracle = check_clean(run(["php", "-n", APPS / entry])) * count
            if check_clean(run(["php", "-n", path])) != oracle:
                raise ValueError(f"{entry}: wrapping changed output")
            expected, traces = observe(extensions(counter), root, entry, oracle)
            if traces:
                raise ValueError(f"{entry}: unexpected native dispatch")
            rounds, first, warm = [], [], []
            for _ in range(opt.rounds):
                sample = run([*extensions(observer), path])
                if sample.stdout != oracle:
                    raise ValueError(f"{entry}: profile output mismatch")
                calls, totals = parse(sample.stderr, root, count, expected)
                rounds.append(calls)
                first.append(totals[0])
                warm.append(statistics.mean(totals[1:]))
            result["apps"][entry] = dict(first_ns=stats(first), warm_ns=stats(warm),
                                         first=summarize(rounds, False), warm=summarize(rounds, True))
    result["load_after"] = os.getloadavg()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

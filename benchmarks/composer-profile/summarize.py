"""Reproduce the two tables from a run.py JSON file."""
import json
import math
import statistics
import sys


def distribution(values):
    ordered = sorted(values)
    return statistics.median(ordered), ordered[math.ceil(.95 * len(ordered)) - 1], ordered[-1]


def samples(data, case, index):
    divisor = (1_000_000, data["batch"] * 1000)[index]
    series = {mode: [] for mode in ("stock", "default", "profiled")}
    for row in data["rounds"]:
        if sorted(row["order"]) != sorted(series) or len(row["samples"][case]) != len(series):
            raise ValueError("unpaired samples")
        for mode, pair in zip(row["order"], row["samples"][case]):
            series[mode].append(pair[index] / divisor)
    return series


def tables(data):
    for index, label in enumerate(("Cold (ms)", "Warm (µs)")):
        print(f"| {label} | Stock PHP | Default | Profiled | Profiled wins vs default |")
        print("|---|---:|---:|---:|---:|")
        for case in data["cases"]:
            values = samples(data, case, index)
            cells = [" / ".join(f"{n:.2f}" for n in distribution(series))
                     for series in values.values()]
            wins = sum(p < d for d, p in zip(values["default"], values["profiled"]))
            print("|", case, "|", " | ".join(cells), f"| {wins}/{len(data['rounds'])} |")
        print()


if __name__ == "__main__":
    with open(sys.argv[1]) as source:
        tables(json.load(source))

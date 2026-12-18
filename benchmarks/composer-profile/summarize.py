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
    series = {"stock": [], "default": [], "profiled": []}
    if "previous_sha256" in data:
        series["previous"] = []
    for row in data["rounds"]:
        if sorted(row["order"]) != sorted(series) or len(row["samples"][case]) != len(series):
            raise ValueError("unpaired samples")
        for mode, pair in zip(row["order"], row["samples"][case]):
            series[mode].append(pair[index] / divisor)
    return series


def tables(data):
    for index, label in enumerate(("Cold (ms)", "Warm (µs)")):
        baseline = "previous" if "previous_sha256" in data else "default"
        extra = " Previous |" if baseline == "previous" else ""
        print(f"| {label} | Stock PHP | Default | Profiled |{extra} Profiled wins vs {baseline} |")
        print("|---|" + "---:|" * (5 if extra else 4))
        for case in data["cases"]:
            values = samples(data, case, index)
            cells = [" / ".join(f"{n:.2f}" for n in distribution(series))
                     for series in values.values()]
            wins = sum(p < d for d, p in zip(values[baseline], values["profiled"]))
            print("|", case, "|", " | ".join(cells), f"| {wins}/{len(data['rounds'])} |")
        print()


if __name__ == "__main__":
    with open(sys.argv[1]) as source:
        tables(json.load(source))

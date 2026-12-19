"""Recompute the report from the compressed stream without Docker."""
from collections import Counter, defaultdict
import gzip
import json
from statistics import median
import sys

from compare import summary, summarize


def aggregate(windows):
    parts = [summary(row) for row in windows]
    durations = [item[4] for row in windows for _, samples, _ in row["results"] for item in samples]
    totals = summarize(durations)
    wall = sum(part["wall"] for part in parts)
    failures = sum(part["failures"] for part in parts)
    outcomes = sum((Counter(part["outcomes"]) for part in parts), Counter())
    totals.update(rps=(len(durations) - failures) / wall, failures=failures, outcomes=dict(outcomes),
                  bad_carts=sum(part["bad_carts"] for part in parts), wall=wall,
                  separate_rps=[part["rps"] for part in parts])
    for i, name in enumerate(("backend", "proxy", "client")):
        cpu = sum(part[name]["cpu_us"] for part in parts)
        current = [pair[i][1] for row in windows for pair in row["readings"][1:]]
        totals[name] = dict(cpu_percent=cpu / (wall * 10000), us_per_request=cpu / len(durations),
                            throttled_us=sum(part[name]["throttled_us"] for part in parts),
                            median_mib=median(current) / 2**20,
                            peak_mib=max(part[name]["peak"] for part in parts) / 2**20)
    return totals


def report(path):
    groups = defaultdict(list)
    cold = {}
    load = []
    with gzip.open(path, "rt") as source:
        print(next(source).strip())
        for line in source:
            row = json.loads(line)
            server = row["server"]
            cold[server, row["block"]] = row["first_login_ns"]
            load.extend(point[0] for point in row["load"])
            key = row["case"], row["clients"], row["seconds"], server
            groups[key].append(row)
    print("first login ns", cold, "load range", min(load), max(load))
    for key in sorted(groups):
        print(*key, json.dumps(aggregate(groups[key])))


if __name__ == "__main__":
    report(sys.argv[1])

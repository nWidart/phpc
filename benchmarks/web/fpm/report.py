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


def route_tails(windows):
    samples = defaultdict(list)
    for window in windows:
        for _, requests, _ in window["results"]:
            for route, _, _, _, duration in requests:
                samples[route].append(duration)
    return {route: {**summarize(values), "over_10ms": sum(v > 10_000_000 for v in values)}
            for route, values in samples.items()}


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
    expected = {(case, n, 0, server) for server in ("fpm", "phpc")
                for case in ("cart", "quote", "mixed") for n in (1, 2, 4, 8)}
    expected.update(("mixed", 4, 15, server) for server in ("fpm", "phpc"))
    if set(groups) != expected or any(sorted(w["block"] for w in rows) != [0, 1]
                                      for rows in groups.values()):
        raise SystemExit("Expected two complete blocks. Check for smoke mode or interrupted runs.")
    print("first login ns", cold, "load range", min(load), max(load))
    for key in sorted(groups):
        stats = aggregate(groups[key])
        if key[2]:
            stats["by_route"] = route_tails(groups[key])
        print(*key, json.dumps(stats))
        if stats["bad_carts"] or stats["failures"]:
            raise SystemExit("Invalid responses or cart state")


if __name__ == "__main__":
    report(sys.argv[1])

"""Generate open-loop arrivals for the private Rust admission example."""
import argparse
import base64
from contextlib import ExitStack
import itertools
import json
import os
from pathlib import Path
import random
import statistics
import struct
import subprocess
import tempfile
import time

SECOND = 1_000_000_000
MESSAGE = struct.Struct("<QQQ")
OUTCOMES = ("stale", "busy", "full", "deadline_rejected", "expired", "validated")
DEFAULT = Path(__file__).resolve().parents[2] / "target/release/examples/admission"


def clock():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC)


def schedule(clients, count, seed):
    """Offer every client one turn per pass. Vary order independently of service."""
    rng = random.Random(seed)
    ids = list(range(clients))
    plan = []
    while len(plan) < count:
        rng.shuffle(ids)
        plan.extend(ids)
    return plan[:count]


def emit(fd, plan, rate, burst):
    # A single atomic pipe write either schedules a slot or loses it. Never
    # wait for the consumer, reschedule late slots or read worker responses.
    if MESSAGE.size > os.fpathconf(fd, "PC_PIPE_BUF"):
        raise ValueError("arrival message exceeds atomic pipe write")
    os.set_blocking(fd, False)
    start = clock() + 10_000_000
    if os.write(fd, struct.pack("<Q", start)) != 8:
        raise ValueError("missing origin")
    dropped = 0
    for seq, client in enumerate(plan):
        due = start + (seq // burst * burst) * SECOND // rate
        while (remaining := due - clock()) > 0:
            if remaining > 200_000:
                time.sleep(min(0.001, (remaining - 150_000) / SECOND))
        try:
            if os.write(fd, MESSAGE.pack(seq, client, clock())) != MESSAGE.size:
                raise ValueError("partial arrival")
        except BlockingIOError:
            dropped += 1
    return dropped


def verify(row, count, workers, queue):
    if (row["received"] + row["dropped"] != count
            or sum(row[k] for k in OUTCOMES) != row["received"]
            or len(row["per_worker"]) != workers or sum(row["per_worker"]) != row["validated"]
            or len(row["steps"]) != 6 or sum(row["steps"]) != row["validated"]
            or row["peak"] > workers * (1 + queue)
            or any(row[k] < 0 for k in (*OUTCOMES, "dropped", "within_2ms", "transfers"))
            or row["transfers"] > row["validated"] - row["steps"][0]
            or (row["policy"] not in ("shared", "memory") and row["transfers"])
            or (not row["dispatch_us"] and (row["deadline_rejected"] or row["expired"]))
            or (row["dispatch_us"] == "adaptive" and not (
                500_000 <= row["adaptive_budget_ns"]["p50"] <= row["adaptive_budget_ns"]["max"] <= 1_600_000))
            or not row["validated"]
            or row["scheduled_ns"]["over_2ms"] + row["within_2ms"] != row["validated"]):
        raise ValueError("missing responses, no completions or invalid admission accounting")


def sample(args, plan, policy, queue, burst, dispatch, cache):
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    env = dict(os.environ, APP_KEY=key, PHPC_POOL_CACHE=cache)
    command = [args.driver, args.executable, policy, *map(str, (
        args.workers, queue, args.clients, args.offers, args.rate, burst, dispatch))]
    with ExitStack() as stack:
        if policy == "memory":
            from memory_owner import owner
            directory = stack.enter_context(tempfile.TemporaryDirectory())
            stack.enter_context(owner([str(args.executable.resolve(strict=True))], directory, key, cache=cache))
            env["PHPC_SESSION_DIR"] = directory
        proc = stack.enter_context(subprocess.Popen(
            command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE))
        if proc.stdout.readline() != b"ready\n":
            raise ValueError("receiver warmup failed")
        try:
            dropped = emit(proc.stdin.fileno(), plan, args.rate, burst)
        finally:
            proc.stdin.close()
        result = proc.stdout.read()
        if proc.wait():
            raise ValueError("receiver failed")
    row = dict(json.loads(result), policy=policy, queue=queue, burst=burst, dispatch_us=dispatch, dropped=dropped)
    verify(row, args.offers, args.workers, queue)
    return row


def summarize(rows):
    median = statistics.median
    out = {k: median(row[k] for row in rows) for k in ("rps", "goodput", "peak")}
    for k in ("producer_late_ns", "ingress_ns", "queue_ns", "scheduled_ns"):
        out[k] = {p: median(row[k][p] for row in rows) for p in ("p50", "p95", "p99")}
        out[k]["worst"] = max(row[k]["max"] for row in rows)
    out["worker_ns"] = {k: {p: median(row["worker_ns"][k][p] for row in rows)
                            for p in ("p50", "p95", "p99")} for k in ("cpu", "wall")}
    out["totals"] = {k: sum(row[k] for row in rows)
                     for k in ("dropped", *OUTCOMES, "within_2ms", "transfers")}
    if rows[0]["dispatch_us"] == "adaptive":
        out["adaptive_budget_ns"] = {p: median(row["adaptive_budget_ns"][p] for row in rows)
                                     for p in ("p50", "p95", "p99")}
    offered = sum(row["received"] + row["dropped"] for row in rows)
    out["offered"] = offered
    out["within_2ms_fraction"] = out["totals"]["within_2ms"] / offered
    out["rejected"] = offered - out["totals"]["validated"]
    return out


def dispatch_budget(value):
    if value == "adaptive":
        return value
    budget = int(value)
    if not 0 <= budget <= 2000:
        raise argparse.ArgumentTypeError("dispatch budget must be 0..2000 or adaptive")
    return budget


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--driver", type=Path, default=DEFAULT)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--clients", type=int, default=64)
    parser.add_argument("--offers", type=int, default=7200)
    parser.add_argument("--rate", type=int, default=14000)
    parser.add_argument("--bursts", type=int, nargs="+", default=[1, 16])
    parser.add_argument("--queues", type=int, nargs="+", default=[0, 1, 3])
    parser.add_argument("--policies", nargs="+", choices=("fixed", "least", "file", "shared", "memory"),
                        default=["fixed", "least"], help="file pins file sessions, shared and memory allow movement")
    parser.add_argument("--dispatch-us", type=dispatch_budget, nargs="+", default=[0],
                        help="latest dispatch from scheduled slot in microseconds, adaptive or 0 to disable expiry")
    parser.add_argument("--seed", type=int, default=17)
    args = parser.parse_args()
    if not (1 <= args.workers <= 32 and 1 <= args.clients <= 4096 and 1 <= args.offers <= 18000
            and 1 <= args.rate <= 1_000_000 and 1 <= args.rounds <= 100
            and all(1 <= b <= args.offers for b in args.bursts)
            and all(0 <= q <= 64 for q in args.queues)
            and len(set(args.dispatch_us)) == len(args.dispatch_us)
            and len(set(args.policies)) == len(args.policies)
            and len(set(args.bursts)) == len(args.bursts) and len(set(args.queues)) == len(args.queues)):
        parser.error("invalid limits or duplicate arms")
    cases = list(itertools.product(args.bursts, args.queues, args.policies, args.dispatch_us))
    rows = []
    before = os.getloadavg()
    with tempfile.TemporaryDirectory() as cache:
        for index in range(args.rounds):
            plan = schedule(args.clients, args.offers, args.seed + index)
            # Reverse adjacent paired policies and queue order each round.
            for burst, queue, policy, dispatch in (reversed(cases) if index % 2 else cases):
                row = sample(args, plan, policy, queue, burst, dispatch, cache)
                rows.append(dict(row, round=index, load=os.getloadavg()))
    summary = []
    for burst, queue, policy, dispatch in cases:
        group = [r for r in rows if (r["burst"], r["queue"], r["policy"], r["dispatch_us"])
                 == (burst, queue, policy, dispatch)]
        summary.append(dict(summarize(group), policy=policy, queue=queue, burst=burst, dispatch_us=dispatch))
    print(json.dumps(dict(config=vars(args), load_before=before, load_after=os.getloadavg(),
                          cpus=os.cpu_count(), summary=summary, samples=rows), default=str))


if __name__ == "__main__":
    main()

"""Measure authenticated standalone workers against an absolute arrival schedule."""
import argparse
import base64
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from auth import request, scenario, worker

SECOND = 1_000_000_000
STALL = 2_000_000


def initialize(barrier, epoch):
    global gate, origin
    gate, origin = barrier, epoch


def lane(index, workers, rate, cycles, command, cache, key):
    samples, timings = [], []

    def measured(*args, **kwargs):
        # Stagger lanes, keep one outstanding request per client and account
        # for missed slots. Never reset a late lane's deadlines or drop work.
        due = start + (len(samples) * workers + index) * SECOND // rate
        now = time.perf_counter_ns()
        while now < due:
            # Long initial sleeps can overrun by milliseconds on macOS and
            # create an artificial backlog at the very first scheduled slot.
            time.sleep(min((due - now) / SECOND, 0.001))
            now = time.perf_counter_ns()
        result = request(*args, **kwargs)
        samples.append((due, now, time.perf_counter_ns()))
        return result

    try:
        with worker(str(index), [command], cache, key, timings=timings) as client:
            scenario(client)
            gate.wait(timeout=90)
            if index == 0:
                origin.value = time.perf_counter_ns() + 20_000_000
            gate.wait(timeout=90)
            start = origin.value
            for _ in range(cycles):
                scenario(client, measured)
            # Finish all lanes before any worker serializes diagnostics at EOF.
            gate.wait(timeout=90)
        if len(samples) != cycles * 18 or len(timings) != len(samples) + 18:
            raise ValueError("incomplete client or worker samples")
        return samples, timings[18:]
    except BaseException:
        gate.abort()
        raise


def percentiles(values):
    ordered = sorted(values)
    return {f"p{p}": ordered[(p * len(ordered) - 1) // 100] for p in (50, 95, 99, 100)}


def summarize(rows, rate):
    points = []
    for index, (requests, timings) in enumerate(rows):
        previous = 0
        for seq, ((due, sent, end), (handle, terminate, finish, cpu)) in enumerate(
                zip(requests, timings, strict=True)):
            wall = handle + terminate + finish
            if sent < max(previous, due) or end < sent or wall <= 0 or cpu > 60 * SECOND:
                raise ValueError("invalid timeline")
            points.append(dict(lane=index, seq=seq, slot=seq % 18, late=sent - due,
                               backlog=max(0, previous - due), wake=sent - max(previous, due),
                               client=end - sent,
                               scheduled=end - due, worker=wall, cpu=cpu,
                               handle=handle, terminate=terminate, finish=finish))
            previous = end
    elapsed = max(r[-1][2] for r, _ in rows) - min(r[0][0] for r, _ in rows)
    # The final arrival is one interval before the end of the offered window.
    elapsed = max(elapsed, len(points) * SECOND // rate)
    fields = ("late", "backlog", "wake", "client", "scheduled", "worker", "cpu", "handle", "terminate", "finish")
    stats = {k: percentiles(t[k] for t in points) for k in fields}
    counts = {k: sum(t[k] > STALL for t in points) for k in fields}
    return dict(requests=len(points), elapsed_ns=elapsed, achieved_rps=len(points) * SECOND / elapsed,
                percentiles_ns=stats, over_2ms=counts,
                scheduled_only_over_2ms=sum(t["scheduled"] > STALL >= t["client"] for t in points),
                client_and_worker_over_2ms=sum(t["client"] > STALL and t["worker"] > STALL for t in points),
                worker_stalls_below_1ms_cpu=sum(t["worker"] > STALL and t["cpu"] < STALL // 2 for t in points),
                slowest_worker_ns=sorted(points, key=lambda x: -x["worker"])[:8],
                slowest_scheduled_ns=sorted(points, key=lambda x: -x["scheduled"])[:8])


def sample(label, command, rate, cache, workers, cycles):
    ctx = multiprocessing.get_context("spawn")
    barrier, epoch = ctx.Barrier(workers), ctx.Value("q", 0)
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    load = os.getloadavg()
    with ProcessPoolExecutor(max_workers=workers, mp_context=ctx,
                             initializer=initialize, initargs=(barrier, epoch)) as clients:
        futures = [clients.submit(lane, i, workers, rate, cycles, command, cache, key)
                   for i in range(workers)]
        rows = [f.result() for f in futures]
    return dict(build=label, rate=rate, workers=workers, cycles=cycles, load_start=load,
                load_end=os.getloadavg(), **summarize(rows, rate))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--workers", type=int, default=8, choices=range(1, 33))
    parser.add_argument("--candidate-workers", type=int, choices=range(1, 33),
                        help="compare another pool size at identical total requests and rate")
    parser.add_argument("--rates", nargs="+", type=int, default=[4000, 10000, 14000])
    parser.add_argument("--cycles", type=int, default=50)
    parser.add_argument("--rounds", type=int, default=4)
    args = parser.parse_args()
    if args.rounds < 2 or args.rounds % 2 or not 1 <= args.cycles <= 1000:
        parser.error("use an even number of rounds >= 2 and 1 to 1000 cycles")
    if len(set(args.rates)) != len(args.rates) or not all(1 <= r <= SECOND for r in args.rates):
        parser.error("use distinct positive rates up to one request per nanosecond")
    workers = args.candidate_workers or args.workers
    cycles, remainder = divmod(args.cycles * args.workers, workers)
    if remainder or not 1 <= cycles <= 1000:
        parser.error("total scenarios must divide evenly into 1 to 1000 cycles per candidate worker")
    builds = [("baseline", args.baseline.resolve(strict=True), args.workers, args.cycles),
              ("candidate", args.candidate.resolve(strict=True), workers, cycles)]
    runs = []
    with tempfile.TemporaryDirectory() as cache:
        for i in range(args.rounds):
            for rate in args.rates[::(-1)**i]:
                for label, command, count, repeats in builds[::(-1)**i]:
                    runs.append(sample(label, command, rate, cache, count, repeats))
    print(json.dumps(dict(scenarios=args.workers * args.cycles, rounds=args.rounds,
                          cpus=os.cpu_count(), failures=0, samples=runs)))


if __name__ == "__main__":
    main()

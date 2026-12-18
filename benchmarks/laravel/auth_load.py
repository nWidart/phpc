"""Authenticated loopback load with one external client process per worker."""
import argparse
import base64
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import statistics
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from auth import request, scenario, worker


def initialize(gate):
    global ready
    ready = gate


def lane(label, command, cache, key, cycles):
    samples = []

    def measured(*args, **kwargs):
        start = time.perf_counter_ns()
        result = request(*args, **kwargs)
        samples.append(time.perf_counter_ns() - start)
        return result

    try:
        with worker(label, command, cache, key) as client:
            scenario(client)
            ready.wait(timeout=90)
            start = time.perf_counter_ns()
            for _ in range(cycles):
                scenario(client, measured)
            end = time.perf_counter_ns()
            if len(samples) != 18 * cycles:
                raise RuntimeError("incomplete scenario")
            return start, end, samples
    except BaseException:
        ready.abort()
        raise


def sample(label, command, cache, args):
    context = multiprocessing.get_context("spawn")
    gate = context.Barrier(args.workers)
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()
    load = os.getloadavg()
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=context,
                             initializer=initialize, initargs=(gate,)) as clients:
        futures = [clients.submit(lane, label, command, cache, key, args.cycles)
                   for _ in range(args.workers)]
        rows = [f.result() for f in futures]
    elapsed = max(row[1] for row in rows) - min(row[0] for row in rows)
    times = sorted(x for _, _, samples in rows for x in samples)
    n = len(times)
    # Equal-sized windows per client avoid weighting faster workers more.
    width = 18 * min(10, max(1, args.cycles // 2))
    early = [t for _, _, samples in rows for t in samples[:width]]
    late = [t for _, _, samples in rows for t in samples[-width:]]
    return dict(runtime=label, requests=n, wall_ns=elapsed, rps=n * 1e9 / elapsed,
                first_median_ns=statistics.median(early), last_median_ns=statistics.median(late),
                load_start=load, load_end=os.getloadavg(), over_2ms=sum(x > 2000000 for x in times),
                latency_ns={f"p{p}": times[(p*n-1)//100] for p in (50, 95, 99, 100)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="stock auth.php or previous executable with --baseline-vm")
    parser.add_argument("--baseline-vm", action="store_true", help="compare two standalone builds")
    parser.add_argument("standalone", type=Path)
    parser.add_argument("--workers", type=int, default=8, choices=range(1, 33))
    parser.add_argument("--cycles", type=int, default=100, choices=range(1, 1001), metavar="N")
    parser.add_argument("--rounds", type=int, default=4)
    args = parser.parse_args()
    if args.rounds < 2 or args.rounds % 2:
        parser.error("use an even number of rounds, at least two")
    reference = args.reference.resolve(strict=True)
    baseline = ("baseline", [reference]) if args.baseline_vm else ("stock", [shutil.which("php"), "-n", reference])
    builds = [baseline, ("standalone", [args.standalone.resolve(strict=True)])]
    runs = []
    with tempfile.TemporaryDirectory() as cache:
        for i in range(args.rounds):
            for label, command in builds[::(-1)**i]:
                runs.append(sample(label, command, cache, args))
    print(json.dumps(dict(workers=args.workers, cycles=args.cycles, samples=runs, failures=0)))


if __name__ == "__main__":
    main()

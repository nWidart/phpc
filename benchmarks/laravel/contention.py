"""Alternate two memory backend revisions. Each directory needs stock/ and worker."""
import argparse
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import tempfile

import admission


def locks(root):
    probe = Path(__file__).with_name("lock_contention.php")
    return json.loads(subprocess.check_output(["php", "-n", probe, root / "stock"]))["cases"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--rate", type=int, default=28000)
    parser.add_argument("--separate", action="store_true",
                        help="run all Laravel measurements before launching any synthetic lock probes")
    args = parser.parse_args()
    if not (2 <= args.rounds <= 100 and args.rounds % 2 == 0 and 1 <= args.rate <= 1000000):
        parser.error("use an even round count from 2 to 100 and a rate from 1 to 1000000")
    variants = {"baseline": args.baseline.resolve(), "candidate": args.candidate.resolve()}
    args.driver = admission.DEFAULT
    args.workers, args.clients, args.offers = 8, 64, 7200
    samples = []
    # Each standalone gets its own private extraction cache. System V owners
    # run sequentially, including the three independent handler controls.
    with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
        caches = dict(zip(variants, (first, second)))
        for index in range(args.rounds):
            plan = admission.schedule(args.clients, args.offers, 17 + index)
            for name in (reversed(variants) if index % 2 else variants):
                root = variants[name]
                args.executable = root / "worker"
                cases = None if args.separate else locks(root)
                load = admission.sample(args, plan, "memory", 3, 16, 1000, caches[name])
                samples.append(dict(round=index, variant=name, cases=cases, load=load, host=os.getloadavg()))
    if args.separate:
        for sample in samples:
            sample["cases"] = locks(variants[sample["variant"]])
            sample["lock_host"] = os.getloadavg()
    summary = {}
    for name in variants:
        group = [s for s in samples if s["variant"] == name]
        stats = {"load": admission.summarize([s["load"] for s in group])}
        for case in group[0]["cases"]:
            rows = [s["cases"][case] for s in group]
            stats[case] = {"ops_per_second": median(r["ops_per_second"] for r in rows)}
            for phase in ("read_us", "read_through_finish_us"):
                stats[case][phase] = {
                    p: (max if p == "max" else median)(r[phase][p] for r in rows)
                    for p in rows[0][phase]
                }
        summary[name] = stats
    print(json.dumps(dict(rate=args.rate, rounds=args.rounds, cpus=os.cpu_count(), separate=args.separate,
                          summary=summary, samples=samples)))


if __name__ == "__main__":
    main()

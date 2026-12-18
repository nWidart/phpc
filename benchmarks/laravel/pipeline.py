"""Compare warm Illuminate Routing pipelines in two reusable Laravel builds.

Both stop cases execute only the first middleware. Their paired deep minus
shallow difference estimates setup and teardown for six unvisited pipes,
including any closure construction. The preflight case separately times the
full kernel lifecycle with an OPTIONS request that stops in HandleCors.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from compare import HERE, launch, summary
from paired import pipeline_trace

CASES = {"full_2": (2, "full"), "stop_2": (2, "stop"),
         "full_8": (8, "full"), "stop_8": (8, "stop"), "preflight": (8, "preflight")}
BUILDS = ("base", "candidate")


def command(root, depth, mode, iterations, warmup):
    cmd = ["php", "-n", "-d", f"extension={root}/native.so"]
    if mode == "preflight":
        return cmd + [HERE / "preflight.php", f"{root}/app", str(iterations), str(warmup)]
    return cmd + [HERE / "pipeline.php", f"{root}/app", str(depth), mode, str(iterations), str(warmup)]


def bench(args, tmp, result):
    env = dict(PATH=os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false", LOG_CHANNEL="stderr",
               APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(), TMPDIR=str(tmp))
    samples = result["samples_ns"]
    if args.expect_lazy:
        for label in BUILDS:
            root = result["builds"][label]
            for mode, visited in (("stop", 1), ("full", 8), ("preflight", 4)):
                cmd = command(root, 8, mode, 1, 1)
                _, err, _ = launch(cmd, tmp, env, PHPC_STATE_DIR=str(tmp / f"trace-{mode}-{label}"),
                                   PHPC_PIPELINE_TRACE="1")
                hits = pipeline_trace(8, visited)
                if err != (hits * 2 if label == "candidate" else b""):
                    raise ValueError(f"{label} {mode} unexpected pipeline trace")
    result["load_start"] = os.getloadavg()
    for i in range(args.rounds):
        # Keep each pair adjacent, reverse build order and rotate case order.
        builds = BUILDS if i % 2 == 0 else BUILDS[::-1]
        cases = list(CASES)
        shift = i // 2 % len(cases)
        cases = cases[shift:] + cases[:shift]
        if i % 2:
            cases.reverse()
        result["order"].append(dict(cases=cases, builds=builds))
        for case in cases:
            depth, mode = CASES[case]
            for label in builds:
                result["running"] = dict(round=i + 1, case=case, build=label)
                root = result["builds"][label]
                cmd = command(root, depth, mode, args.iterations, result["warmup"])
                out, err, _ = launch(cmd, tmp, env, PHPC_STATE_DIR=str(tmp / f"{i}-{case}-{label}"))
                if err:
                    raise ValueError(f"Unexpected stderr: {err[:300]!r}")
                observed = json.loads(out)
                proof = "headers" if mode == "preflight" else "order"
                if not isinstance(observed, dict) or set(observed) != {"elapsed_ns", proof, "status", "laravel", "php"}:
                    raise ValueError(f"Unexpected pipeline output: {out[:300]!r}")
                elapsed = observed.pop("elapsed_ns")
                if (type(elapsed) is not int or elapsed <= 0
                        or observed != result["verified"].setdefault(case, observed)):
                    raise ValueError(f"Invalid timing or inconsistent pipeline result: {out[:300]!r}")
                samples[case][label].append(elapsed / args.iterations)
    result["load_end"] = os.getloadavg()
    del result["running"]

    samples["unused_tail_6"] = {
        label: [deep - shallow for deep, shallow in zip(samples["stop_8"][label], samples["stop_2"][label])]
        for label in BUILDS
    }
    for case, pair in samples.items():
        saved = [a - b for a, b in zip(pair["base"], pair["candidate"])]
        result["stats_ns"][case] = dict(base=summary(pair["base"]), candidate=summary(pair["candidate"]),
                                        paired_saved=summary(saved), candidate_wins=sum(d > 0 for d in saved))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in BUILDS:
        parser.add_argument(label, type=Path, help="reusable build containing native.so and app/")
    parser.add_argument("--expect-lazy", action="store_true", help="require lazy dispatch only in candidate")
    parser.add_argument("--rounds", default=20, type=int)
    parser.add_argument("--iterations", default=10000, type=int)
    args = parser.parse_args()
    if min(args.rounds, args.iterations) < 1:
        parser.error("positive round and iteration counts required")
    result = dict(failed=True, expect_lazy=args.expect_lazy, cpus=os.cpu_count(), rounds=args.rounds, iterations=args.iterations, warmup=100,
                  builds={label: str(getattr(args, label).resolve()) for label in BUILDS},
                  units="ns per fresh pipeline or OPTIONS request, percentiles of process means. Paired savings are base minus "
                        "candidate. unused_tail_6 is stop_8 minus stop_2 within each round.",
                  order=[], verified={}, samples_ns={case: {k: [] for k in BUILDS} for case in CASES}, stats_ns={})
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args, Path(tmp).resolve(), result)
        result["failed"] = False
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    print(json.dumps(result, indent=2))
    return int(result["failed"])


if __name__ == "__main__":
    raise SystemExit(main())

"""Measure memory-session directory checks and route dispatch in three reusable builds."""
import argparse
import base64
from collections import Counter
from itertools import permutations
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import tempfile

import auth_profile


def preflight(name, build):
    entry = build / "app/auth.php"
    if ("posix_access(" in entry.read_text()) != (name != "baseline"):
        raise ValueError(f"{name}: wrong directory guard")
    # Keep traces outside the timed workers. Exercise the live helper paths
    # without logging headers, cookies or responses.
    with tempfile.TemporaryDirectory() as state:
        env = dict(PATH="", TMPDIR=state, PHPC_STATE_DIR=state,
                   APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(),
                   APP_ENV="probe", APP_DEBUG="false", PHPC_DISPATCH_TRACE="1")
        probe = subprocess.run([shutil.which("php"), "-n", "-d", f"extension={build}/native.so",
                                entry, "--auth"], cwd=state, env=env, capture_output=True, timeout=60,
                               input=b"GET /who HTTP/1.1\r\nHost: localhost\r\nAccept: application/json\r\n\r\n" * 3)
    expected = Counter()
    if name == "dispatch":
        expected = Counter({"phpc_dispatch decodedPath": 15, "phpc_dispatch fullUrl": 9,
                            "phpc_dispatch dependency Illuminate\\Http\\Request": 3,
                            "phpc_dispatch dependency ProbeScope": 3})
    if (probe.returncode or probe.stdout.count(b"HTTP/1.1 200 OK") != 3
            or Counter(probe.stderr.decode().splitlines()) != expected):
        raise ValueError(f"{name}: unexpected dispatch or response")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "filesystem", "dispatch"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--cycles", type=int, default=100)
    args = parser.parse_args()
    if not 2 <= args.cycles <= 500:
        parser.error("use 2 to 500 cycles")
    builds = {k: getattr(args, k).resolve() for k in ("baseline", "filesystem", "dispatch")}
    for name, build in builds.items():
        preflight(name, build)
    rows = []
    for mode in ("phases", "framework"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name, build in builds.items():
                app = root / name
                shutil.copytree(build / "app", app)
                if auth_profile.instrument(app, False, mode) != "build":
                    raise ValueError("expected staged auth worker")
            for index, order in enumerate(permutations(builds)):
                for name in order:
                    result = auth_profile.measure(root / name, builds[name], args.cycles, False, mode, True, "build")
                    phases = result["distribution"]["phases"]
                    metrics = {k: phases[k + "_ns"] for k in ("total", "directory", "handle", "terminate")}
                    if mode == "framework":
                        for site in ("CallableDispatcher.resolveParameters", "HandleCors.hasMatchingPath"):
                            item = result["distribution"]["hotspots"]["handle." + site]
                            expected = 16 if site.startswith("Callable") else 18
                            if item["calls"] != expected * args.cycles:
                                raise ValueError("unexpected dispatch frequency")
                            metrics[site] = item["self_ns"]
                    rows.append(dict(mode=mode, round=index, name=name, ns=metrics, host=os.getloadavg()))
    summary = {}
    for mode in ("phases", "framework"):
        runs = [r for r in rows if r["mode"] == mode]
        summary[mode] = {}
        for key in runs[0]["ns"]:
            variants, times = {}, {}
            for name in builds:
                group = [r["ns"][key] for r in runs if r["name"] == name]
                times[name] = [r["p50"] for r in group]
                variants[name] = {p: (max if p == "maximum" else median)(r[p] for r in group)
                                  for p in group[0]}
            for left, right in (("baseline", "filesystem"), ("filesystem", "dispatch"), ("baseline", "dispatch")):
                saved = [a - b for a, b in zip(times[left], times[right], strict=True)]
                variants[left + "_to_" + right] = dict(paired_ns=median(saved), wins=sum(t > 0 for t in saved))
            summary[mode][key] = variants
    print(json.dumps(dict(builds=builds, cycles=args.cycles, cpus=os.cpu_count(), summary=summary, samples=rows),
                     default=str))


if __name__ == "__main__":
    main()

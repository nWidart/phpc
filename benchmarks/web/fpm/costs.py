"""Measure serial worker handoffs, then compare uninstrumented sites under load."""
from contextlib import ExitStack
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid

import compare as bench
from client import MIX
from report import aggregate
from run import summarize

PROBE = bench.HERE / "probe"
LOAD = ("plain", "joined-raw", "fpm", "joined", "plain-raw")
CLOCKS = ("timed", "timed-raw", "timed-joined", "timed-joined-raw")


def build(dist, php, image, stack):
    control = image + "-control"
    meta = bench.build(dist, php, control)
    stack.callback(bench.cleanup, "image", "rm", control)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        server = bench.ROOT / "server"
        shutil.copytree(server / "src", root / "server/src")
        shutil.copytree(PROBE, root / "probe", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("Cargo.toml", "Cargo.lock"):
            shutil.copy(server / name, root / "server")
        for path in (dist / meta["sdk"], dist / (meta["sdk"] + ".sha256"), bench.HERE / "index.php"):
            shutil.copy(path, root)
        shutil.copy(bench.HERE.parent / "app/index.php", root / "quote.php")
        subprocess.run(["docker", "build", "--provenance=false", "-t", image, "--build-arg",
                        "CONTROL=" + control, "-f", PROBE / "Dockerfile", root], check=True, timeout=900)
    stack.callback(bench.cleanup, "image", "rm", image)
    return meta


def phases(row):
    # The worker may send END before the supervisor processes the response head.
    tx, decoded, reply, headers, done, end, load, inflate, calls, inflates = row
    assert 0 < tx <= decoded <= reply <= headers <= end
    assert reply <= done <= end and 0 <= inflate <= load <= done - decoded
    return dict(request=decoded - tx, headers=headers - reply, completion=end - done,
                loader=load, inflate=inflate, remainder=load - inflate)


def read_spans(app, row):
    data = subprocess.check_output(["docker", "exec", app, "cat", "/tmp/spans"], timeout=10)
    # Row zero is unused. Skip login and five warm cycles, then the final cart check.
    records = list(struct.iter_unpack("=10Q", data))[1:]
    records = [item for item in records if any(item)]
    samples = row["results"][0][1]
    assert len(records) == 1 + 5 * len(MIX) + len(samples) + 1
    records = records[1 + 5 * len(MIX):-1]
    for record, (route, _, _, start, elapsed) in zip(records, samples, strict=True):
        phases(record)
        assert start <= record[0] <= record[5] <= start + elapsed
        assert record[8] == 1 + (route == "quote")
        assert record[9] == (0 if row["server"].endswith("-raw") else record[8])
    return records


def window(image, name, block, output):
    timed = name in CLOCKS
    kind = "fpm" if name == "fpm" else "phpc"
    with (bench.servers(image, kind, site="/" + name, workers=1 if timed else 2) as (app, proxy, client),
          ExitStack() as stack):
        meters = [stack.enter_context(bench.channel(cid, "sh", "-ec", bench.METER))
                  for cid in (app, proxy, client[0])]
        row = bench.measure(client, meters, 100, "mixed", 1 if timed else 4, 512 if timed else 600, 0)
        row.update(server=name, block=block)
        stats = bench.summary(row)
        if timed:
            row["spans"] = read_spans(app, row)
        output.write(json.dumps(row, separators=(",", ":")) + "\n")
        output.flush()
        print(name, block, stats["rps"], stats["failures"], stats["bad_carts"], flush=True)
        assert not stats["failures"] and not stats["bad_carts"]
        bench.docker("exec", app, "grep", "-qx", "oom_kill 0", "/sys/fs/cgroup/memory.events")


def run(image, meta, output):
    checks = {}
    for name in (*CLOCKS, *LOAD):
        if name != "fpm":
            checks[name] = bench.verify(image, "/" + name, 1 if name in CLOCKS else 2)
    meta.update(checks=checks, start=datetime.now(timezone.utc).isoformat(),
                revision=subprocess.check_output(["git", "-C", bench.ROOT, "rev-parse", "HEAD"], text=True).strip(),
                sizes=bench.docker("run", "--rm", "--network=none", *bench.LIMITS, image, "stat", "-c",
                                   "%n %s", *["/" + name for name in LOAD if name != "fpm"]))
    output.write(json.dumps(meta) + "\n")
    for block, order in enumerate((CLOCKS, CLOCKS[::-1])):
        for name in order:
            window(image, name, block, output)
    for block in range(len(LOAD)):
        for name in LOAD[block:] + LOAD[:block]:
            window(image, name, block, output)


def report(path):
    with gzip.open(path, "rt") as source:
        meta = json.loads(next(source))
        rows = [json.loads(line) for line in source]
    print(meta["start"], meta["revision"], meta["sizes"])
    load = [sample[0] for row in rows for sample in row["load"]]
    print("Load", min(load), max(load))
    for name in (*CLOCKS, *LOAD):
        part = [r for r in rows if r["server"] == name]
        assert [r["block"] for r in part] == list(range(2 if name in CLOCKS else len(LOAD)))
        stats = aggregate(part)
        assert not stats["failures"] and not stats["bad_carts"]
        if name in CLOCKS:
            values = [phases(span) for row in part for span in row["spans"]]
            stats["phases"] = {key: summarize([item[key] for item in values]) for key in values[0]}
        print(name, json.dumps(stats))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        report(sys.argv[1])
    else:
        dist, php, path = map(Path, sys.argv[1:])
        image = "phpc-costs-" + uuid.uuid4().hex[:12]
        with gzip.open(path, "xt", compresslevel=5) as output, ExitStack() as stack:
            run(image, build(dist, php, image, stack), output)

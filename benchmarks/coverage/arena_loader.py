"""Measure the first and repeated launches of relocated macOS loader pairs."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import dispatch_apps as apps
from arena_build import CASES, EXPECTED, SIDES
from arena_sdk import verify
from process_rss import run_once

PAIRS = [f"{app}-{mode}" for app in CASES for mode in ("compressed", "raw")]


def check_loader(binary, side):
    # zlib calls elsewhere in PHP say nothing about the linked VM reader.
    symbol = "_zend_file_cache_script_load"
    calls = []
    with subprocess.Popen(["otool", "-tvV", "-p", symbol, binary],
                          stdout=subprocess.PIPE) as tool:
        for line in tool.stdout:
            if line.rstrip() == symbol.encode() + b":":
                break
        for line in tool.stdout:
            if line.startswith(b"_"):
                break
            match = re.search(rb"symbol stub for: _(inflate|uncompress)$", line)
            if match:
                calls.append(match[1])
    expected = [b"uncompress"] if side == "before" else [b"inflate", b"inflate"]
    if calls != expected:
        raise ValueError(f"{binary}: unexpected loader calls {calls}")


def inspect(root, name):
    pair = root / "pairs" / name
    payload = (pair / "images.bin").read_bytes()
    modules = {}
    for row in (pair / "images.h").read_bytes().splitlines():
        path, _, stored, length, asset = row[1:-2].split(b", ")
        if asset == b"0":
            key = bytes.fromhex(path[1:-1].replace(b"\\x", b"").decode())
            if not 0 < int(stored) <= int(length) or key in modules:
                raise ValueError(f"{name}: invalid VM table")
            modules[key] = int(stored) < int(length)
    compressed = name.endswith("-compressed")
    if not modules or any(value != compressed for value in modules.values()):
        raise ValueError(f"{name}: unexpected module storage")
    sizes = {}
    for side in SIDES:
        binary = root / "moved" / side / name
        archive = root / side / "install/libphpc.a"
        link = (pair / f"{side}.map").read_text(errors="surrogateescape")
        index, = re.findall(r"^(\[ *\d+\]) " + re.escape(str(archive)) +
                            r"\(embedded_cache\.o\)$", link, re.M)
        if not re.search(r"^0x\w+\s+0x\w+\s+" + re.escape(index) +
                         r" _zend_file_cache_script_load$", link, re.M):
            raise ValueError(f"{binary}: wrong loader")
        apps.run(["codesign", "--verify", binary])
        check_loader(binary, side)
        data = binary.read_bytes()
        if payload not in data:
            raise ValueError(f"{binary}: wrong payload")
        sizes[side] = dict(bytes=len(data), sha256=apps.digest(data))
    return modules, dict(binaries=sizes, payload_bytes=len(payload),
                         payload_sha256=apps.digest(payload), modules=len(modules))


def launch(root, name, side, secret, trace=False):
    app = name.split("-")[0]
    case = "json" if app == "laravel" else app
    with tempfile.TemporaryDirectory(dir=root) as state:
        env = dict(PATH="", LINES="24", COLUMNS="80", APP_KEY=secret,
                   PHPC_STATE_DIR=state, TMPDIR=state)
        if trace:
            env.update(PHPC_TRACE="1", PHPC_VM_TRACE="1")
        out, err, ns, rss = run_once([root / "moved" / side / name], cwd=state, env=env)
        if out != EXPECTED[case] or min(ns, rss) <= 0:
            raise ValueError(f"{name} {side}: unexpected output or measurement {out[:120]!r}")
        if trace and app == "literal":
            if err != b"phpc_vm main.php\n" + b"phpc_vm data.php\n" * 3:
                raise ValueError(f"unexpected literal trace {err[:200]!r}")
        else:
            apps.validate(err, app, case, 0, trace)
        return err if trace else [ns, rss]


def measure(root, rounds):
    verify(root)
    secret = apps.key()
    modules = {}
    for name in PAIRS:
        modules[name], info = inspect(root, name)
        yield dict(pair=name, **info)
    for phase in ("first", "A", "B"):
        for i in range(1 if phase == "first" else rounds):
            for j in range(len(PAIRS)):
                k = (j + i) % len(PAIRS)
                name = PAIRS[k]
                order = SIDES if (i + k + (phase == "B")) % 2 == 0 else SIDES[::-1]
                load = os.getloadavg()
                started = datetime.now().astimezone().isoformat()
                samples = {side: launch(root, name, side, secret) for side in order}
                yield dict(phase=phase, round=i, pair=name, started=started, load=load,
                           samples_ns_rss_bytes=samples)
        if phase == "first":
            for app in CASES:
                traces = []
                for name in (f"{app}-compressed", f"{app}-raw"):
                    for side in SIDES:
                        trace = launch(root, name, side, secret, trace=True)
                        paths = re.findall(rb"^phpc_vm (.+)$", trace, re.M)
                        if not paths or set(paths) - modules[name].keys():
                            raise ValueError(f"{name}: missing VM image")
                        traces.append(trace)
                if len(set(traces)) != 1:
                    raise ValueError(f"{app}: traces differ")
                yield dict(app=app, loads=len(paths), trace_sha256=apps.digest(traces[0]))
    yield dict(finished=datetime.now().astimezone().isoformat(), load=os.getloadavg())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--rounds", type=int, default=40)
    args = parser.parse_args()
    if args.rounds <= 0 or args.rounds % 2:
        parser.error("rounds must be positive and even")
    for record in measure(args.root.resolve(), args.rounds):
        print(json.dumps(record), flush=True)

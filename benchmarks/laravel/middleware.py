"""Isolate framework middleware costs in a disposable PHP process per sample."""
import argparse
import base64
import json
import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
from compare import HERE, launch, summary

MODES = ("full", "no-web", "no-global", "route-only")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="directory from build --composer --laravel-di")
    parser.add_argument("--rounds", default=12, type=int)
    parser.add_argument("--requests", default=1000, type=int)
    args = parser.parse_args()
    if min(args.rounds, args.requests) < 1:
        parser.error("positive round and request counts required")
    root = args.build.resolve()
    cmd = ["php", "-n", "-d", f"extension={root}/native.so", HERE / "profile.php", root / "app", str(args.requests)]
    result = dict(load_start=os.getloadavg(), requests=args.requests, middleware={}, samples={}, stats={})
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(PATH=os.environ["PATH"], APP_ENV="testing", APP_DEBUG="false",
                   APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(), TMPDIR=tmp)
        for i in range(args.rounds):
            index = (i // 2) % len(MODES)
            order = MODES[index:] + MODES[:index]
            for mode in (order if i % 2 == 0 else order[::-1]):
                out, trace, _ = launch(cmd + [mode], tmp, env, PHPC_STATE_DIR=str(Path(tmp)/mode))
                values = json.loads(out)
                stack = {name: values.pop(name) for name in ("global", "route")}
                currency = "App\\Http\\Middleware\\QuoteCurrency"
                if (trace or currency not in stack["route"] or
                        (stack["route"] == [currency]) != (mode in ("no-web", "route-only")) or
                        (not stack["global"]) != (mode in ("no-global", "route-only")) or
                        result["middleware"].setdefault(mode, stack) != stack):
                    raise ValueError(f"{mode} has unexpected middleware or stderr: {stack} {trace[:200]!r}")
                sample = {name: elapsed/args.requests for name, elapsed in values.items()}
                sample["total"] = sum(sample.values())
                result["samples"].setdefault(mode, []).append(sample)
    result["load_end"] = os.getloadavg()
    for mode, samples in result["samples"].items():
        result["stats"][mode] = {name: summary([s[name] for s in samples]) for name in samples[0]}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

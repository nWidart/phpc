#!/usr/bin/env python3
"""Replay the final macOS link before phpc removes the generated inputs."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main(args):
    if "images.s" not in args:
        os.execv("/usr/bin/cc", ["cc", *args])
    out = Path(os.environ["PAIR"])
    for name in ("images.h", "images.bin"):
        shutil.copyfile(name, out / name)
    for side in ("before", "direct"):
        flags = args.copy()
        if side == "direct":
            archive = os.environ["PHPC_EMBED_RUNTIME"] + "/libphpc.a"
            flags[flags.index(archive)] = os.environ["NEXT_ARCHIVE"]
            flags[flags.index("-o") + 1] = str(out / "direct")
        subprocess.run(["/usr/bin/cc", *flags, f"-Wl,-map,{out}/{side}.map"], check=True)


if __name__ == "__main__":
    main(sys.argv[1:])

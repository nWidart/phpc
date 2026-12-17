"""Exchange Laravel cookies across fresh PHP processes in both directions."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

PROBE = Path(__file__).resolve().with_suffix(".php")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, required=True, help="stock Laravel application")
    parser.add_argument("--build", type=Path, required=True, help="reusable HTTP build directory")
    args = parser.parse_args()
    build = args.build.resolve()
    commands = {
        "stock": ["php", "-n", PROBE, args.stock.resolve()],
        "build": ["php", "-n", "-d", f"extension={build}/native.so", PROBE, build / "app"],
    }

    def run(side, mode, keys, cookies=None):
        # Keep keys and cookies off argv, the environment, disk and diagnostics.
        data = json.dumps([keys, cookies]).encode()
        proc = subprocess.run([*commands[side], side, mode], input=data, capture_output=True,
                              env={"PATH": os.environ["PATH"]}, timeout=30)
        failure = f"{side} {mode} failed"
        if proc.returncode or proc.stderr:
            line = re.fullmatch(rb"check_encryption.php:([0-9]+)\n", proc.stderr)
            raise SystemExit(f"{failure} at check_encryption.php:{int(line[1])}" if line else failure)
        try:
            return json.loads(proc.stdout)
        except ValueError:
            raise SystemExit(failure) from None

    for writer, reader in (("stock", "build"), ("build", "stock")):
        keys = [secrets.token_hex(32) for _ in range(2)]
        cookies = run(writer, "issue", keys)
        if run(reader, "read", keys, cookies) != "ok":
            raise SystemExit(f"{reader} did not confirm interoperability")
        print(f"{writer} -> {reader} encrypted cookies OK")


if __name__ == "__main__":
    main()

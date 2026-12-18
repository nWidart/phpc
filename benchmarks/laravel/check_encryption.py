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
    parser.add_argument("--native", action="store_true", help="require the cookies specialization")
    args = parser.parse_args()
    build = args.build.resolve()
    commands = {
        "stock": ["php", "-n", PROBE, args.stock.resolve()],
        "build": ["php", "-n", "-d", f"extension={build}/native.so", PROBE, build / "app"],
    }

    def run(side, mode, keys, cookies=None):
        # Keep keys and cookies off argv, the environment, disk and diagnostics.
        data = json.dumps([keys, cookies]).encode()
        env = {"PATH": os.environ["PATH"]}
        expected = b""
        if mode == "codec":
            env["PHPC_ENVELOPE_TRACE"] = "1"
            if side == "build" and args.native:
                expected = b"phpc_envelope pack\nphpc_envelope unpack\n"
        proc = subprocess.run([*commands[side], side, mode], input=data, capture_output=True,
                              env=env, timeout=30)
        failure = f"{side} {mode} failed"
        if proc.returncode or proc.stderr != expected:
            line = re.fullmatch(rb"check_encryption.php:([0-9]+)\n", proc.stderr)
            raise SystemExit(f"{failure} at check_encryption.php:{int(line[1])}" if line else failure)
        try:
            return json.loads(proc.stdout)
        except ValueError:
            raise SystemExit(failure) from None

    for writer, reader in (("stock", "build"), ("build", "stock")):
        keys = [secrets.token_hex(32) for _ in range(2)]
        if run(writer, "codec", keys) != "ok":
            raise SystemExit(f"{writer} did not confirm codec checks")
        cookies = run(writer, "issue", keys)
        if run(reader, "read", keys, cookies) != "ok":
            raise SystemExit(f"{reader} did not confirm interoperability")
        print(f"{writer} -> {reader} encrypted cookies OK")


if __name__ == "__main__":
    main()

"""Transfer the two SDK probes to a clean runner. Only use trusted artifacts."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import target


def verify(bundle):
    info = json.loads((bundle / "target.json").read_bytes())
    sdk = info["sdk"]
    target.require(info["schema_version"] == 1, "unsupported target report")
    system, arch = target.host()
    target.require((sdk["platform"], sdk["arch"]) == (system, arch), "wrong deployment target")
    with tempfile.TemporaryDirectory(prefix="moved probes ") as tmp:
        root = Path(tmp).resolve()
        # GitHub artifact downloads lose execute bits. Validate both private
        # copies before running either, without needing readelf or otool.
        for name in ("simple", "composer"):
            path = root / name
            shutil.copyfile(bundle / name, path)
            target.check_arch(path, system, arch, executable=True)
            target.require(target.digest(path) == info["deployment"][name]["sha256"],
                           f"changed {name} executable")
        for name in ("simple", "composer"):
            path = root / name
            path.chmod(0o700)
            target.require(target.execute(path, sdk) == info["deployment"][name]["extensions"],
                           f"changed {name} extension registry")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--build-from", type=Path, help="build a new bundle from an installed SDK")
    args = parser.parse_args()
    if args.build_from:
        info = target.report(args.build_from, [], export=args.bundle)
        with (args.bundle / "target.json").open("x") as output:
            json.dump(info, output, indent=2, sort_keys=True)
    else:
        target.require(os.geteuid() != 0, "verify as an unprivileged user")
        verify(args.bundle)
        print("Verified relocated plain and Composer executables against the target report")


if __name__ == "__main__":
    try:
        main()
    except target.CheckError as error:
        sys.exit(f"sdk-target: {error}")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, shutil.Error):
        sys.exit("sdk-target: invalid or unreadable SDK, probe bundle or report")

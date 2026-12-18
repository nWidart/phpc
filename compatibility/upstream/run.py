"""Verify the reviewed PHP 8.4.29 selection before invoking the PHPT driver."""
import argparse
import hashlib
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "php-8.4.29.sha256"


def reviewed_paths(root):
    paths = []
    for line in MANIFEST.read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        path = root / name
        if (Path(name).is_absolute() or not path.is_relative_to(root)
                or path.resolve(strict=True) != path or path.suffix != ".phpt"):
            raise ValueError(f"invalid or symlinked test path: {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch: {name}")
        paths.append(name)
    if len(paths) != 90 or len(set(paths)) != len(paths):
        raise ValueError("expected 90 distinct reviewed PHPTs")
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--php-src", required=True, type=Path, help="trusted php-8.4.29 checkout")
    parser.add_argument("--phpc", type=Path, default=HERE.parents[1] / "target/release/phpc")
    parser.add_argument("--jobs", type=int, choices=(1, 2), default=2)
    parser.add_argument("--json", action="store_true", help="emit the driver's full JSON report")
    parser.add_argument("--baseline", choices=("host", "sdk"), default="host",
                        help="reference PHP for embedded runs")
    parser.add_argument("--auto-extensions", action="store_true", help="select extensions for each linked test")
    args = parser.parse_args()
    if not os.environ.get("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to the embedded runtime installation")
    try:
        root = args.php_src.resolve(strict=True)
        paths = reviewed_paths(root)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    command = [sys.executable, "-B", HERE.parent / "phpt.py", "--embedded",
               "--php-src", root, "--phpc", args.phpc, "--jobs", str(args.jobs),
               "--timeout", "30"]
    command.extend(["--baseline", args.baseline])
    if args.auto_extensions:
        command.append("--auto-extensions")
    if args.json:
        command.append("--json")
    os.execv(sys.executable, [*command, *paths])


if __name__ == "__main__":
    main()

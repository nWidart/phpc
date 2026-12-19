"""Build on macOS, move the artifact directory, then check on a compatible Mac."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PAIR = ["bcmath", "calendar"]
FULL = PAIR + ["intl"]


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build(out, shared_pair):
    phpc = ROOT / "target/release/phpc"
    inventory = json.loads(subprocess.check_output([phpc, "extensions"], timeout=30))
    required = PAIR if shared_pair else FULL
    kinds = {name: inventory["modules"][name]["kind"] for name in required}
    shared = [name for name, kind in kinds.items() if kind == "shared"]
    if any(kind not in ("built-in", "shared") for kind in kinds.values()):
        raise ValueError(f"unavailable extensions: {kinds}")
    if shared_pair and shared != PAIR:
        raise ValueError(f"expected shared BCMath and Calendar: {kinds}")

    out.mkdir(parents=True)
    binary = out / "tool"
    # The one-line add() proves native dispatch only without the scalar cost rule.
    subprocess.run([phpc, "standalone", "--extensions", ",".join(required),
                    Path(__file__).with_name("smoke.php"), binary],
                   stdout=sys.stderr, check=True, timeout=300,
                   env=dict(os.environ, PHPC_COST_MODEL="0"))
    manifest = {
        "arch": platform.machine(), "php": inventory["version"],
        "binary": inventory["php"], "extension_dir": inventory["extension_dir"],
        "required": required, "shared": shared, "sha256": digest(binary),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def check(artifact):
    manifest = json.loads((artifact / "manifest.json").read_text())
    required, shared = manifest["required"], manifest["shared"]
    if manifest["arch"] != platform.machine():
        raise ValueError(f"wrong architecture: {manifest['arch']}")
    if (required not in (PAIR, FULL) or shared != [x for x in required if x in shared]
            or (required == PAIR and shared != PAIR)):
        raise ValueError("invalid extension selection")

    # Use sandbox parameters so build paths cannot change the profile syntax.
    profile = """
    (version 1)
    (allow default)
    (deny network*)
    (deny file-read* (subpath "/opt/homebrew") (subpath "/usr/local")
        (literal (param "PHP")) (subpath (param "EXTENSIONS"))
        (subpath (param "REPO")) (subpath (param "ARTIFACT")))
    """
    with tempfile.TemporaryDirectory(prefix="phpc smoke ") as tmp:
        root = Path(tmp).resolve()
        binary = root / "moved tool"
        shutil.copyfile(artifact / "tool", binary)
        if digest(binary) != manifest["sha256"]:
            raise ValueError("standalone checksum mismatch")
        binary.chmod(0o700)  # Artifact transport may drop the executable bit.
        cmd = ["/usr/bin/sandbox-exec", "-D", f"PHP={manifest['binary']}",
               "-D", f"EXTENSIONS={manifest['extension_dir']}", "-D", f"REPO={ROOT}",
               "-D", f"ARTIFACT={artifact}", "-p", profile, binary, "one argument"]
        expected = f"{manifest['php']} one argument 100000000000000000000.00 42"
        if "intl" in required:
            cmd.append("intl")
            expected += " é"

        def launch(runtime, native):
            result = subprocess.run(cmd, cwd=root, capture_output=True, timeout=60, env={
                "PATH": "", "TMPDIR": str(root), "PHPC_TRACE": "1", "PHPC_CACHE_TRACE": "1",
            })
            trace = (f"phpc_cache phpc-runtime {runtime}\n"
                     f"phpc_cache phpc-native {native}\nphpc_native_0 native\n")
            if (result.returncode or result.stdout != (expected + "\n").encode()
                    or result.stderr != trace.encode()):
                raise ValueError(f"{runtime} launch failed ({result.returncode}): "
                                 f"stdout={result.stdout!r} stderr={result.stderr!r}")

        launch("published", "published")
        runtime, = root.glob("phpc-runtime-*")
        actual = sorted(path.stem for path in runtime.glob("*.so"))
        if actual != sorted(["opcache"] + shared):
            raise ValueError(f"unexpected cached modules: {actual}")
        launch("verified", "verified")
        for name in shared:
            # Change one byte without changing file length or permissions.
            module = runtime / f"{name}.so"
            original = module.rename(root / module.name)
            shutil.copy(original, module)
            with module.open("r+b") as stream:
                first = stream.read(1)[0]
                stream.seek(0)
                stream.write(bytes([first ^ 1]))
            launch("private", "verified")
            original.replace(module)
    return {**manifest, "macos": platform.mac_ver()[0], "cold": True, "warm": True,
            "recovered_modules": shared}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    builder = modes.add_parser("build")
    builder.add_argument("directory", type=Path)
    builder.add_argument("--shared-pair", action="store_true",
                         help="require shared BCMath and Calendar, omit intl")
    modes.add_parser("check").add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    try:
        if args.command == "build":
            result = build(directory, args.shared_pair)
        else:
            result = check(directory)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"standalone smoke: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

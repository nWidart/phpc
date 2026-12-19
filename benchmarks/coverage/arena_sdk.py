"""Clone one Apple Silicon HYBRID build tree and replace just its cache object."""
import argparse
from pathlib import Path
import subprocess

from dispatch_apps import ROOT, digest, run

REVISIONS = {"before": "d109236864c85ed88f14243d83a1ddd8f3f683f1",
             "direct": "f8b343a58f0f7f251c963e6241f2f258473d7178"}


def members(path):
    # Keep duplicate names and order. The Darwin archive index and timestamps
    # change after ar -r, even for an otherwise identical set of objects.
    with path.open("rb") as stream:
        if stream.read(8) != b"!<arch>\n":
            raise ValueError(f"{path}: expected an ar archive")
        while header := stream.read(60):
            if header[58:] != b"`\n":
                raise ValueError(f"{path}: invalid member header")
            size = int(header[48:58])
            name = header[:16].strip()
            data = stream.read(size)
            if len(data) != size:
                raise ValueError(f"{path}: truncated member")
            if name.startswith(b"#1/"):
                length = int(name[3:])
                name, data = data[:length].rstrip(b"\0"), data[length:]
            stream.read(size % 2)
            if not name.startswith(b"__.SYMDEF"):
                yield name, digest(data)


def verify(root):
    objects = []
    for side, rev in REVISIONS.items():
        tree = root / side
        loader = run(["git", "show", f"{rev}:experiments/embedded/load.inc"], cwd=ROOT).stdout
        if (tree / "adapter/load.inc").read_bytes() != loader:
            raise ValueError(f"{side}: wrong loader source")
        archive = tree / "install/libphpc.a"
        cache = (tree / "embedded_cache.o").read_bytes()
        entries = list(members(archive))
        if [sha for name, sha in entries if name == b"embedded_cache.o"] != [digest(cache)]:
            raise ValueError(f"{side}: wrong cache object")
        objects.append(entries)
    a, b = objects
    if len(a) != len(b) or [x[0] for x, y in zip(a, b) if x != y] != [b"embedded_cache.o"]:
        raise ValueError("expected only the cache object to differ")


def prepare(base, root):
    if root.is_relative_to(base) or any(c.isspace() or c == "," for c in str(root)):
        raise ValueError("use a separate directory without spaces or commas")
    for side, rev in REVISIONS.items():
        tree = root / side
        if tree.exists() or tree.is_symlink():
            raise FileExistsError(tree)
        subprocess.run(["cp", "-cR", base, tree], check=True)
        for rel in ("Makefile", "install/bin/php-config"):
            path = tree / rel
            if path.resolve() != path or str(base) not in path.read_text():
                raise ValueError(f"cannot retarget {path}")
            path.write_text(path.read_text().replace(str(base), str(tree)))
        adapter = tree / "adapter"
        adapter.mkdir()
        for name in ("build.py", "load.inc"):
            source = run(["git", "show", f"{rev}:experiments/embedded/{name}"], cwd=ROOT)
            (adapter / name).write_bytes(source.stdout)
        subprocess.run(["python3", "-B", "-c", "from adapter import build; build.adapt(build.Path.cwd())"],
                       cwd=tree, check=True)
        (tree / "embedded_cache.o").unlink()
        subprocess.run(["make", "-f", "Makefile", "-f", ROOT / "experiments/embedded/runtime.mk",
                        "embedded_cache.o"], cwd=tree, check=True)
        subprocess.run(["ar", "-r", "install/libphpc.a", "embedded_cache.o"], cwd=tree, check=True)
    verify(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    prepare(args.base.resolve(), args.root.resolve(strict=True))

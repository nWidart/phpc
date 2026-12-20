"""Index tracked PHPT blobs from a pinned, local php-src tag without checking it out."""
import argparse
from collections import defaultdict
import hashlib
import io
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
RELEASES = {
    "8.4.29": ("7d70f887545452179c543abf44c97d643498f62d", 21720),
    "8.3.38": ("f6fe56c38cca57485263e248f4d9b346869b14c0", 19745),
}
SHARD_SIZE = 256


def git(repo, *args, data=b""):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "--no-lazy-fetch", "-C", repo, *args], input=data)


def scan(repo, version):
    commit, count = RELEASES[version]
    tag = f"refs/tags/php-{version}^{{commit}}"
    if git(repo, "rev-parse", "--verify", tag).decode().strip() != commit:
        raise ValueError(f"php-{version} does not resolve to {commit}")
    objects = {}
    for entry in git(repo, "ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
        if not entry.endswith(b".phpt"):
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, oid = metadata.split()
        path = raw_path.decode()
        if (kind != b"blob" or mode not in (b"100644", b"100755") or path in objects
                or not path.isprintable() or set(path.split("/")) & {"", ".", ".."}):
            raise ValueError("invalid or duplicate PHPT tree entry")
        objects[path] = oid
    if len(objects) != count:
        raise ValueError(f"expected {count} tracked PHPTs, got {len(objects)}")

    # Batch by object ID. Git supplies the original bytes even in a dirty checkout.
    request = b"".join(oid + b"\n" for oid in objects.values())
    stream = io.BytesIO(git(repo, "cat-file", "--batch", data=request))
    pins = {}
    for path, oid in objects.items():
        actual, kind, size = stream.readline().split()
        blob = stream.read(int(size))
        header = b"blob %d\0" % len(blob)
        if (actual != oid or kind != b"blob" or len(blob) != int(size)
                or stream.read(1) != b"\n" or hashlib.sha1(header + blob).hexdigest().encode() != oid):
            raise ValueError(f"invalid Git blob for {path}")
        pins[path] = hashlib.sha256(blob).hexdigest()
    if stream.read():
        raise ValueError("extra Git batch output")
    return pins


def release_digest(repo, version, path):
    """SHA-256 of one tracked regular file at the pinned release, from Git objects only."""
    commit = RELEASES[version][0]
    if not path.isprintable() or set(path.split("/")) & {"", ".", ".."}:
        raise ValueError(f"unsafe release path: {path}")
    entry = git(repo, "--literal-pathspecs", "ls-tree", "-z", "--full-tree", commit, "--", path)
    if not entry.endswith(b"\0") or entry.count(b"\0") != 1:
        raise ValueError(f"missing or ambiguous release file: {path}")
    metadata, _, raw_path = entry[:-1].partition(b"\t")
    mode, kind, oid = metadata.split()
    if raw_path != path.encode() or kind != b"blob" or mode not in (b"100644", b"100755"):
        raise ValueError(f"not a regular release file: {path}")
    blob = git(repo, "cat-file", "blob", oid.decode())
    if hashlib.sha1(b"blob %d\0" % len(blob) + blob).hexdigest().encode() != oid:
        raise ValueError(f"invalid Git blob for {path}")
    return hashlib.sha256(blob).hexdigest()


def shards(pins):
    suites = defaultdict(list)
    for path in sorted(pins):
        parts = path.split("/")
        suite = "/".join(parts[:2]) if parts[0] in ("ext", "sapi") else parts[0]
        suites[suite].append(f"{pins[path]}  {path}\n")
    for suite, lines in sorted(suites.items()):
        for start in range(0, len(lines), SHARD_SIZE):
            name = f"{suite}/{start // SHARD_SIZE + 1:03}"
            yield name, "".join(lines[start:start + SHARD_SIZE]).encode()


def manifest(version, pins):
    lines = [f"php-{version} {RELEASES[version][0]} {len(pins)}\n"]
    for name, data in shards(pins):
        lines.append(f"{hashlib.sha256(data).hexdigest()}  {len(data.splitlines())}  {name}\n")
    return "".join(lines).encode()


def inventory(repo, version):
    pins = scan(repo, version)
    if manifest(version, pins) != (HERE / f"php-{version}.shards").read_bytes():
        raise ValueError("inventory differs from frozen shard manifest")
    return pins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=RELEASES)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--shard", help="print SHA-256 and path for one shard or 'all'")
    args = parser.parse_args()
    try:
        pins = inventory(args.repo, args.version)
        if not args.shard:
            sys.stdout.buffer.write(manifest(args.version, pins))
            return
        for name, data in shards(pins):
            if args.shard in (name, "all"):
                sys.stdout.buffer.write(data)
                if name == args.shard:
                    return
        if args.shard != "all":
            parser.error("unknown shard")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

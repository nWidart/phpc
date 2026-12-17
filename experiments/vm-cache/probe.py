"""Probe the stock PHP CLI file cache using only disposable synthetic scripts."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile


def expect(command, output="", status=0, diagnostic=""):
    result = subprocess.run(command, capture_output=True, text=True)
    if (result.returncode != status or result.stdout.strip() != output
            or diagnostic not in result.stderr):
        raise SystemExit(f"Expected exit {status}, stdout {output!r}, "
                         f"diagnostic {diagnostic!r}. Got {result}")


def probe(root, php="php", other=None):
    cache = root / "cache"
    cache.mkdir()
    entry = root / "entry.php"
    flags = [
        "-n", "-d", "zend_extension=opcache", "-d", "opcache.enable_cli=1",
        "-d", f"opcache.lockfile_path={root}", "-d", f"opcache.file_cache={cache}",
        "-d", "opcache.file_cache_only=1", "-d", "opcache.file_update_protection=0",
        "-d", "opcache.validate_timestamps=0", "-d", "opcache.log_verbosity_level=2",
    ]

    def run(binary, path, marker):
        expect([binary, *flags, path], f"{marker} {path}")

    def artifact(path, exclude=None):
        # The observed layout is <system ID>/<absolute script path>.bin.
        suffix = path.relative_to("/").with_suffix(".php.bin")
        candidates = (d / suffix for d in cache.iterdir())
        hits = [p for p in candidates if p != exclude and p.is_file() and p.stat().st_size]
        if len(hits) != 1:
            raise SystemExit(f"Expected one new cache file for {path}, got {hits}")
        return hits[0]

    def version(binary):
        return subprocess.check_output([binary, "-n", "-r", "echo PHP_VERSION;"], text=True)

    primary = version(php)
    entry.write_text('<?php echo "A ", __FILE__;')
    run(php, entry, "A")
    original = artifact(entry)
    namespace = original.relative_to(cache).parts[0]
    print(f"cold PHP {primary}: A, {original.stat().st_size} bytes in {namespace}")

    entry.write_text('<?php echo "B ", __FILE__;')
    expect([php, "-n", entry], f"B {entry}")
    run(php, entry, "A")
    print("same path: uncached B, fresh CLI with disk cache A")

    if other:
        alternate = version(other)
        if alternate == primary:
            raise SystemExit("Supply a different PHP version for the second CLI")
        run(other, entry, "B")
        second = artifact(entry, exclude=original)
        run(php, entry, "A")
        print(f"PHP {alternate}: B in {second.relative_to(cache).parts[0]}, original still A")
    else:
        print("version comparison skipped (supply a second CLI)")

    moved = root / "moved" / entry.name
    moved.parent.mkdir()
    entry.rename(moved)
    if not original.stat().st_size:
        raise SystemExit("Original cache missing before CLI open test")
    expect([php, *flags, entry], status=1, diagnostic=f"Could not open input file: {entry}")
    print("missing entry: CLI open failed (exit 1)")
    run(php, moved, "B")
    fresh = artifact(moved)
    print("moved entry: B with new __FILE__ and separate cache file")

    # Last operation. No bytecode remains, and compile_file never runs the target.
    fresh.write_bytes(b"")
    compile_only = 'exit(opcache_compile_file($argv[1]) ? 0 : 1);'
    expect([php, *flags, "-r", compile_only, moved], diagnostic="cannot read from file")
    if not fresh.stat().st_size:
        raise SystemExit("Empty cache file was not rebuilt")
    print("zero-byte cache: read warning, compile-only succeeded and repopulated file")


if __name__ == "__main__":
    if len(sys.argv) > 3:
        raise SystemExit("usage: python3 probe.py [php [other-php]]")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as directory:
        probe(Path(directory).resolve(), *sys.argv[1:])

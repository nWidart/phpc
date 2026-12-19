"""Map LLVM functions to repository locations without retaining symbol names."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess


def digest(data):
    return hashlib.sha256(data).hexdigest()


def output(*args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, timeout=300, **kwargs).stdout


def llvm(language, name):
    if language == "rust":
        lib = Path(output("rustc", "--print", "target-libdir").decode().strip())
        return lib.parent / "bin" / name
    return shutil.which(name) or output("xcrun", "--find", name).decode().strip()


def functions(language, directory, binary):
    profiles = list(directory.glob("*.profraw"))
    minimum = 3 if language == "rust" else 1  # run, pack and exec
    if len(profiles) < minimum or any(
        p.is_symlink() or not p.is_file() or not p.stat().st_size
        or not re.fullmatch(r"[0-9]+[.]profraw", p.name) for p in profiles
    ):
        raise ValueError("missing profile")
    merged = directory / "merged.profdata"
    commands = [
        [llvm(language, "llvm-profdata"), "merge", "-sparse", *profiles, "-o", merged],
        [llvm(language, "llvm-cov"), "export", binary, "-instr-profile", merged],
    ]
    for command in commands:
        result = subprocess.run(command, capture_output=True, timeout=120, check=True)
        # LLVM can exit successfully after dropping incompatible counters.
        if result.stderr:
            raise ValueError("coverage warning")
    data, = json.loads(result.stdout)["data"]
    return data["functions"]


def c_location(lines, sources, start, end):
    # native.c combines templates and generated code. Attribute only an exact,
    # unique sequence of whole lines, including the opening and closing lines.
    block = b"\n" + b"\n".join(lines[start - 1:end]) + b"\n"
    matches = []
    for path, source in sources.items():
        offset = source.find(block)
        if offset >= 0:
            if source.find(block, offset + 1) >= 0:
                return None
            first = source.count(b"\n", 0, offset) + 1
            matches.append((path, first, first + end - start))
    return matches[0] if len(matches) == 1 else None


def collect(root, directory, binary):
    sources = {str(p.relative_to(root)): b"\n" + p.read_bytes() + b"\n"
               for p in (root / "src").rglob("*.c")}
    hits = set()
    gaps = defaultdict(int)
    objects = list(directory.glob("object.*"))
    if not objects or any(p.is_symlink() or not p.is_dir() for p in objects):
        raise ValueError("no instrumented extension")
    binaries = [(directory, binary)] + [(p, p / "native.so") for p in objects]
    for folder, executable in binaries:
        rust = folder == directory
        language = "rust" if rust else "c"
        if not rust:
            lines = (folder / "native.c").read_bytes().splitlines()
        for item in functions(language, folder, executable):
            if type(item["count"]) is not int or item["count"] < 0:
                raise ValueError("invalid counter")
            if item["count"] == 0:
                continue
            # Rust emits multiple code regions per function. Count the
            # enclosing source span once, including unexecuted branches.
            file_id = item["regions"][0][5]
            regions = [r for r in item["regions"] if r[5] == file_id and r[7] == 0]
            start = min(r[0] for r in regions)
            end = max(r[2] for r in regions)
            if not (type(start) is int and type(end) is int and 0 < start <= end):
                raise ValueError("invalid region")
            filename = Path(item["filenames"][file_id])
            if rust:
                if not filename.is_relative_to(root / "src") or filename.suffix != ".rs":
                    gaps["external_rust"] += 1
                    continue
                path = str(filename.relative_to(root))
                if not re.fullmatch(r"src/[a-zA-Z0-9_./-]+[.]rs", path) or ".." in filename.parts:
                    raise ValueError("invalid source")
                location = path, start, end
            elif filename.name == "native.c":
                location = c_location(lines, sources, start, end)
                if location is None:
                    gaps["unmapped_c"] += 1
                    continue
            else:
                gaps["external_c"] += 1
                continue
            hits.add(location)
    return hits, dict(gaps)

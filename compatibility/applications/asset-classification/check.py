"""Probe strict Composer packaging of static bytes and PHP lookalikes."""

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
REASON = "PHP tag in an unclassified resource"
MODULE = b"<?php return 42;\n"
SHORT = b"<? echo 42; ?>"
# Original byte patterns, not valid font files or copies of distribution assets.
COLLISIONS = {
    "round.woff2": b"wOF2\x00\x80<?=\x16\xfe",
    "bold.woff2": b"wOF2\xff<?=\x13\x00?>\xaa",
    "variable.ttf": b"\x00\x01\x00\x00<?=;\x90",
    "example.js": b'/** <p><?php echo caption(); ?></p> */\n',
    "worker.min.js": b'const blob = `x<?=>=y?>z<?=;w`;\n',
}
NEGATIVE = {
    "mixed.html": b"<b><?PhP\necho 7; ?></b>",
    "echo.js": b"const id = <?= 7 ?>;",
    "hidden.ttf": b"\x00\xff" + MODULE,
    "broken.bin": b"<?=; ?>\x00" + MODULE,
    "broken.js": b'const text = "<?=; ?> <?= $price ?>";',
    "answer.php.js": MODULE,
    "answer.woff2": MODULE,
    "answer": MODULE,
}
DATA = {
    "plain.woff2": b"wOF2\x00\xff< =\x80\r\n",
    "plain.ttf": b"\x00\x01\x00\x00\x80\xfe\xff" * 64,
    "plain.js": b'const op = "?>";\r\n',
    "renamed.bin": b'const op = "?>";\r\n',
}


def compare(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: expected {expected!r}, got {actual!r}")


def inspect(php, name, data):
    hits = [(m.start(), m.group().decode()) for m in re.finditer(rb"<\?(?:php|=)", data, re.I)]
    results = []
    for short in (0, 1):
        output = subprocess.check_output(
            [php, "-n", "-d", f"short_open_tag={short}", HERE / "tags.php"],
            input=data, timeout=30)
        tags, parses = json.loads(output)
        results.append((tags, parses))
    print(f"{name}: audit markers {hits}")
    for mode, (tags, parses) in enumerate(results):
        first = tags[0] if tags else None
        print(f"  short_open_tag={mode} first={first} parses={parses}")
    return results


def check_collisions(php, files):
    shapes = []
    for name, data in files.items():
        off, on = inspect(php, name, data)
        shapes.append(([tag for _, tag in off[0]], off[1], on[1]))
    # The long tag in the comment parses under either setting. The three
    # binary samples and the two echo tags in the worker do not.
    expected = [(["<?="], False, False)] * 3 + [
        (["<?php"], True, True), (["<?=", "<?="], False, False)]
    compare("PHP tag forms and parse results", sorted(shapes), sorted(expected))


def wordpress(path):
    # Reuse the existing pin and paths without running the site or extracting the ZIP.
    site = runpy.run_path(str(HERE.parent / "wordpress/check.py"))
    data = path.read_bytes()
    compare("WordPress SHA-256", hashlib.sha256(data).hexdigest(),
            site["PINS"]["wordpress-7.1.5.zip"])
    with zipfile.ZipFile(BytesIO(data)) as archive:
        return {Path(name).name: archive.read("wordpress/" + name)
                for name in sorted(site["ASSETS"])}


def exercise(command, directory, sealed=False):
    env = {"HOME": str(directory), "TMPDIR": str(directory), "PATH": ""}
    for name, data in DATA.items():
        args = [*command, name] + (["--sealed"] if sealed else [])
        run = subprocess.run(args, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=60)
        compare(name, (run.returncode, run.stdout, run.stderr), (0, data, b""))


def probe(phpc, sdk, archive, root):
    php = sdk / "bin/php"
    moved = root / "moved"
    moved.mkdir()
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        app = Path(scratch) / "app"
        assets = app / "lang"
        assets.mkdir(parents=True)
        entry = app / "main.php"
        shutil.copyfile(HERE / "main.php", entry)
        (app / "composer.json").write_text(json.dumps({
            "name": "compat/assets", "version": "1.0.0", "repositories": [{"packagist.org": False}]
        }))
        env = {"PHPC_EMBED_RUNTIME": str(sdk), "PATH": f"{sdk}/bin:{os.environ['PATH']}",
               "HOME": scratch, "TMPDIR": scratch, "COMPOSER_DISABLE_NETWORK": "1"}

        def tool(*args, check=True):
            return subprocess.run(args, cwd=app, env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=300, check=check)

        def audit(files):
            for name, data in files.items():
                (assets / name).write_bytes(data)
            report = json.loads(tool(phpc, "audit", entry).stdout)
            compare("audit warnings", report["warnings"], [])
            plan = report["plan"]
            compare("exclusions", plan["excluded"], [])
            compare("templates", plan["templates"], [])
            compare("PHP modules", set(plan["modules"]),
                    {str(p.relative_to(app)) for p in app.rglob("*.php")})
            protected = set(plan["modules"]) | set(plan["blocked"])
            compare("readable modules or blockers", protected.intersection(plan["resources"]), set())
            return plan

        composer = shutil.which("composer")
        if not composer:
            raise ValueError("install Composer 2 on PATH")
        tool(php, "-n", composer, "--no-plugins", "--no-scripts",
             "--no-interaction", "update", "--no-dev", "--no-audit")
        (assets / "answer.php").write_bytes(MODULE)
        off, on = inspect(php, "short.js", SHORT)
        compare("short off", off, ([], True))
        compare("short on", on, ([[0, "<?"]], True))
        short = audit({"short.js": SHORT})
        short_readable = "lang/short.js" in short["resources"]
        if short_readable:
            compare("short blockers", short["blocked"], {})
            print("BLOCKED: bare short-tag PHP would be readable as a resource", flush=True)
        else:
            compare("short blockers", short["blocked"], {"lang/short.js": REASON})
        (assets / "short.js").unlink()  # Never submit the short-tag probe to a build.

        if archive:
            originals = wordpress(archive)
            check_collisions(php, originals)
            compare("distribution blockers", audit(originals)["blocked"],
                    {"lang/" + name: REASON for name in originals})
            for name in originals:
                (assets / name).unlink()

        check_collisions(php, COLLISIONS)
        blocked = COLLISIONS | NEGATIVE
        expected = {"lang/" + name: REASON for name in blocked}
        plan = audit(blocked)
        compare("strict blockers", plan["blocked"], expected)
        output = Path(scratch) / "probe"
        build = (phpc, "standalone", "--embedded", "--composer", entry, output)
        failure = tool(*build, check=False)
        compare("strict build exit", failure.returncode, 1)
        compare("published rejected build", output.exists(), False)
        diagnostics = ["phpc: cannot build without source:"]
        diagnostics.extend(f"{path}: {REASON}" for path in sorted(expected))
        compare("strict build diagnostics", failure.stderr.decode().splitlines(), diagnostics)
        print(f"Strict audit and build rejected all {len(blocked)} controls")
        for name in blocked:
            (assets / name).unlink()

        plan = audit(DATA)
        compare("data blockers", plan["blocked"], {})
        compare("data inventory", {p for p in plan["resources"] if p.startswith("lang/")},
                {"lang/" + name for name in DATA})
        for path in plan["resources"]:
            if b"<?" in (app / path).read_bytes():
                raise ValueError(f"refusing to build an ambiguous resource: {path}")
        exercise([php, "-n", entry], app)
        tool(*build)
        output.rename(moved / "probe")

    exercise([moved / "probe"], moved, sealed=True)
    print("Stock and relocated bytes match. Both PHP modules execute without readable source.")
    return not short_readable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[2] / "target/debug/phpc")
    parser.add_argument("--wordpress-zip", type=Path, help="optional pinned 7.1.5 archive")
    args = parser.parse_args()
    if not os.environ.get("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to an embedded SDK installation")
    sdk = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve(strict=True)
    with tempfile.TemporaryDirectory() as directory:
        if not probe(args.phpc.resolve(strict=True), sdk, args.wordpress_zip, Path(directory).resolve()):
            sys.exit("FAIL strict classification: short-tag PHP accepted as data")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        print(f"Tool failure: {error}\n{error.stderr!r}", file=sys.stderr)
        sys.exit(2)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(f"FAIL classification: {error}", file=sys.stderr)
        sys.exit(2)

"""Compare bounded source reads and opt-in name lookup before and after relocation."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LIMIT = 8192
# Only these exact pairs may be published. Never serialize bytes from a plugin.
PUBLIC = {"fixture.php": "Fixture greeting", "edge.php": "Edge"}
RAW = {**PUBLIC, "split.php": "Cut", "undeclared.php": "Other", "body.php": "Body marker"}
MISSING = b"Plugin header missing\n"
WARNING = ("\nWarning: file_get_contents(/__phpc__/plugin/{}): Failed to open stream: "
           "operation failed in /__phpc__/main.php on line 5\n")


def write_names(app, declarations):
    entries = []
    for path, name in declarations.items():
        if (not re.fullmatch(r"[a-z]+\.php", path)
                or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 ]{0,63}", name) or name != name.strip()):
            raise ValueError("invalid public declaration")
        with (app / "plugin" / path).open("rb") as source:
            prefix = source.read(LIMIT)
        # Require the declared value in the leading docblock, on a complete line.
        header = re.match(rb"<\?php\n/\*\*\n +\* Plugin Name: ([^\n]+)\n"
                          rb"(?: \* Version: [0-9.]+\n)? \*/", prefix)
        if not header or header[1] != name.encode():
            raise ValueError(f"{path}: public header mismatch")
        entries.append(f"    '{path}' => '{name}',\n")
    (app / "names.php").write_text("<?php\nreturn [\n" + "".join(entries) + "];\n")


def stage(app):
    shutil.copyfile(HERE / "main.php", app / "main.php")
    plugins = app / "plugin"
    plugins.mkdir()
    original = (HERE / "plugin.php").read_bytes()
    body = original.split(b" */\n", 1)[1]
    start = b"<?php\n/**\n"
    edge = b" * Plugin Name: Edge\n */"
    split = b" * Plugin Name: Cut"
    variants = {
        "fixture.php": original,
        "missing.php": b"<?php\n" + body,
        "malformed.php": original.replace(b"Plugin Name:", b"Plugin Name"),
        "empty.php": original.replace(b"Fixture greeting", b""),
        "edge.php": start.ljust(LIMIT - len(edge)) + edge + b"\n" + body,
        "split.php": start.ljust(LIMIT - len(split)) + split + b"off\n */\n" + body,
        "late.php": b"<?php\n".ljust(LIMIT) + b"\n/**\n * Plugin Name: Late\n */\n" + body,
        "undeclared.php": original.replace(b"Fixture greeting", b"Other"),
        "body.php": b"<?php\n$example = <<<'TEXT'\nPlugin Name: Body marker\nTEXT;\n" + body,
    }
    for path, data in variants.items():
        (plugins / path).write_bytes(data)
    write_names(app, PUBLIC)
    return list(variants)


def request(command, state, mode, plugin, phase, expected, active):
    env = {"HOME": str(state), "TMPDIR": str(state), "PATH": ""}
    result = subprocess.run([*command, mode, plugin, phase], cwd=state, env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
    label = f"{state.parent.name} {state.name} {phase}"
    actual = (result.returncode, result.stdout, result.stderr)
    for channel, got, want in zip(("exit", "stdout", "stderr"), actual, expected):
        if got != want:
            raise ValueError(f"{label}: unexpected {channel} (exit {result.returncode})")
    files = {path.name: path.read_bytes() for path in state.iterdir()}
    if files != ({"active": f"{plugin}:!".encode()} if active else {}):
        raise ValueError(f"{label}: unexpected activation state")
    return result


def exercise(command, root, plugins, *, moved):
    for plugin in plugins:
        for mode, names in (("raw", RAW), ("metadata", PUBLIC)):
            state = root / f"{mode}-{plugin}"
            state.mkdir(parents=True)
            blocked = moved and mode == "raw"
            warning = WARNING.format(plugin).encode() if blocked else b""
            active = plugin in names and not blocked
            expected = (5, warning, MISSING)
            if active:
                digest = hashlib.sha256(names[plugin].encode()).hexdigest()
                expected = (0, f"activated {digest}\n".encode(), b"")
            activation = request(command, state, mode, plugin, "activate", expected, active)
            page = b"Hello!\n" if active else b"Hello\n"
            request(command, state, mode, plugin, "render", (0, page, b""), active)
            if blocked:
                print(f"BLOCKED {plugin} activation (exit {activation.returncode})")
                print(activation.stdout.decode(), end="")
                print(activation.stderr.decode(), end="")
            if blocked and plugin in RAW:
                # Replay a real stock activation without transferring any source.
                shutil.copyfile(root.parent / "stock" / state.name / "active", state / "active")
                request(command, state, mode, plugin, "render", (0, warning + b"Hello!\n", b""), True)
                print(f"BLOCKED {plugin} stock-activated render (exit 0, same warning before Hello!)")
    print(f"{root.name}: checked both modes for {len(plugins)} plugins, diagnostics and saved state")


def run(root, sdk, phpc):
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        app = Path(scratch)
        plugins = stage(app)
        exercise([sdk / "bin/php", "-n", app / "main.php"], root / "stock", plugins, moved=False)
        env = {"PATH": f"{sdk}/bin:{os.environ['PATH']}", "PHPC_EMBED_RUNTIME": str(sdk),
               "HOME": scratch, "TMPDIR": scratch}
        subprocess.run([phpc, "standalone", "--embedded", app / "main.php", app / "probe",
                        "names.php", *("plugin/" + name for name in plugins)],
                       cwd=app, env=env, stdin=subprocess.DEVNULL, check=True, timeout=120)
        (app / "probe").rename(root / "moved")
    exercise([root / "moved"], root / "relocated", plugins, moved=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpc", type=Path, default=HERE.parents[2] / "target/debug/phpc")
    args = parser.parse_args()
    if not os.environ.get("PHPC_EMBED_RUNTIME"):
        parser.error("set PHPC_EMBED_RUNTIME to an embedded SDK installation")
    sdk = Path(os.environ["PHPC_EMBED_RUNTIME"]).resolve(strict=True)
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory).resolve(), sdk, args.phpc.resolve(strict=True))
    sys.exit("FAIL transparent discovery: compiled PHP has no source stream")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"FAIL plugin metadata: {error}", file=sys.stderr)
        sys.exit(2)

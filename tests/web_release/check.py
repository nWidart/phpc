"""Consume trusted release downloads from fresh application directories."""
import argparse
import base64
from contextlib import contextmanager
import os
from pathlib import Path
import platform
import re
import select
import shutil
import subprocess
import tempfile
from time import monotonic

from application import REPO, edit, fixture, record, unpack
from containers import check as containers
from journey import page, register, returning


@contextmanager
def serve(cwd, env, *cmd):
    with tempfile.TemporaryFile() as log, subprocess.Popen(
            [*cmd, "--port", "0"], cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=log) as child:
        try:
            assert select.select([child.stdout], [], [], 180)[0], "startup timed out"
            line = child.stdout.readline()
            match = re.fullmatch(rb"Listening on http://127\.0\.0\.1:(\d+)\n", line)
            assert match, line
            yield int(match[1]), log
        finally:
            child.terminate()
            try:
                child.wait(15)
            except subprocess.TimeoutExpired:
                child.kill()
                raise
            log.seek(0)
            print(log.read().decode()[-1500:], flush=True)


def cli(root, app, view, kind, config, dist):
    archive, = dist.glob("phpc-web-sdk-*.tar.gz")
    start = monotonic()
    sdk = unpack(archive, root)
    env = dict(PATH=f"{sdk}/bin:{os.environ['PATH']}", PHPC_EMBED_RUNTIME=str(sdk),
               HOME=os.environ["HOME"], XDG_CACHE_HOME=str(root / "cache"))
    subprocess.run(["composer", "install", "--no-dev", "--no-plugins", "--no-scripts",
                    "--no-interaction", "--optimize-autoloader"], cwd=app, env=env, check=True)
    flags = []
    if kind == "laravel":
        for args in [["ci", "--ignore-scripts", "--no-audit", "--no-fund"], ["run", "build"]]:
            subprocess.run(["npm", *args], cwd=app, env=env, check=True)
        flags = ["--trust-laravel"]
    state = root / "state"
    state.mkdir(mode=0o700)
    runtime = dict(config, PHPC_STATE_DIR=str(state))
    preview = ["phpc", "serve", *flags]
    for phase, version in [("cold", "A"), ("warm", "A"), ("edit", "B")]:
        if phase == "warm" and kind == "laravel":
            missing = dict(env, **runtime)
            del missing["APP_KEY"]
            failed = subprocess.run([*preview, "--port", "0"], cwd=app, env=missing,
                                    capture_output=True, timeout=60)
            assert failed.returncode and not failed.stdout, failed
            assert b"export the existing Laravel APP_KEY" in failed.stderr, failed
            print("Missing APP_KEY rejected. Restoring the original key.")
        before = monotonic()
        if phase == "edit":
            edit(view)
        with serve(app, dict(env, **runtime), *preview) as (port, log):
            page(port, {}, version)
            record(phase, before)
            if phase == "cold":
                record("install", start)
                clients = register(port)
            else:
                returning(port, clients)
            log.seek(0)
            expected = b"reusing compiled web build" if phase == "warm" else b"building web executable"
            assert expected in log.read(), phase

    live = root / "live"
    live.mkdir()
    before = monotonic()
    output = subprocess.check_output(["phpc", "build", "--web", *(flags or ["--composer"]),
                                      "public/index.php", "-o", "../site"], cwd=app, env=env)
    print(output.decode())
    assert re.search(rb"\b0 native functions\b", output), output
    site = (root / "site").rename(live / "site")
    for path in [app, sdk, root / "cache"]:
        shutil.rmtree(path)
    with serve(live, dict(runtime, PATH=""), site) as (port, _):
        page(port, {}, "B")
        record("export", before)
        returning(port, clients)
        register(port, "B")


def main():
    if not __debug__:
        raise SystemExit("unset PYTHONOPTIMIZE for acceptance checks")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["cli", "compose", "docker"])
    parser.add_argument("dist", type=Path)
    args = parser.parse_args()
    for kind in ["composer", "laravel"]:
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            assert REPO not in root.parents, "set TMPDIR outside checkout"
            print(args.mode, kind, platform.platform(), os.getloadavg(), flush=True)
            app, view = fixture(root, kind)
            config = dict(APP_ENV="production", APP_DEBUG="false")
            if kind == "laravel":
                config.update(APP_KEY="base64:" + base64.b64encode(os.urandom(32)).decode(),
                              LOG_CHANNEL="stderr", SESSION_DRIVER="file", CACHE_STORE="file")
            if args.mode == "cli":
                cli(root, app, view, kind, config, args.dist.resolve())
            else:
                containers(root, app, view, kind, config, args.dist.resolve(), args.mode)
            print("PASS", args.mode, kind, flush=True)


if __name__ == "__main__":
    main()

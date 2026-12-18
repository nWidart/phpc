"""Check sequential Laravel session handoff and replacement across PHP processes.

Run shared_auth.py STOCK_AUTH_PHP STANDALONE with the moved auth fixture and
its standalone build. No two requests against a session run concurrently.
"""
import argparse
import base64
from contextlib import ExitStack
import http.client
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from auth import request, scenario, worker


def run(label, first, second):
    key = "base64:" + base64.b64encode(os.urandom(32)).decode()

    def start(command, directory, timings=None):
        # auth.worker supplies a fresh, private state and TMPDIR for each
        # process. Add only the session directory to its clean environment.
        cmd = [shutil.which("env"), f"PHPC_SESSION_DIR={directory}", *command]
        return worker(label, cmd, key=key, timings=timings)

    step = 0
    stale = live = None
    timings = []
    with tempfile.TemporaryDirectory() as shared, start(first, shared) as left, ExitStack() as slot:
        right = slot.enter_context(start(second, shared))

        def alternate(_, path, jar, status, expected, **kwargs):
            nonlocal step, right, stale, live
            step += 1
            if step == 10:
                # The retiring process handled both logins. Its replacement
                # must recognize user 1 on /fail and user 2 on /private.
                slot.close()
                right = slot.enter_context(start(second, shared, timings))
            if path == "/logout":
                stale = jar
            live = request(left if step % 2 else right, path, jar, status, expected, **kwargs)
            return live

        scenario(None, alternate)
        if step != 18 or not stale or not live or not any(Path(shared).iterdir()):
            raise RuntimeError("incomplete shared session scenario")

        # The scenario already crosses live CSRF tokens and checks the stale
        # jar on /who. Also try the protected routes with these cookies.
        denied = {"message": "Unauthenticated."}
        request(left, "/private", stale, 401, denied)
        request(right, "/logout", live, 419, {"message": "CSRF token mismatch."},
                token=stale["XSRF-TOKEN"])
        with tempfile.TemporaryDirectory() as isolated, start(first, isolated) as other:
            request(other, "/private", live, 401, denied)
        request(left, "/private", live, 200, dict(before=2, after=2, visit=7, rotated=False))

    if len(timings) != 6:  # Steps 10, 12, 14, 16, 18 and the rejected logout.
        raise RuntimeError("incomplete replacement timings")
    print(f"{label}: shared auth, worker replacement and isolation passed", flush=True)


def check_directory(command):
    """Refuse invalid roots at startup and a replaced store on the next request."""
    with tempfile.TemporaryDirectory() as root:
        base = Path(root)
        sessions = base / "sessions"
        sessions.mkdir(mode=0o700)
        alias = base / "alias"
        alias.symlink_to(sessions, target_is_directory=True)
        public = base / "public"
        public.mkdir()
        public.chmod(0o755)
        key = "base64:" + base64.b64encode(os.urandom(32)).decode()
        for directory in (base / "missing", alias, public, base):
            env = dict(PATH="", TMPDIR=root, APP_KEY=key, APP_ENV="probe", APP_DEBUG="false",
                       LOG_CHANNEL="stderr", PHPC_STATE_DIR=str(base / "state"),
                       PHPC_SESSION_DIR=str(directory))
            result = subprocess.run([*command, "--auth"], env=env, input=b"", capture_output=True,
                                    cwd=root, timeout=60)
            if result.returncode != 1 or result.stdout or not result.stderr.startswith(b"Worker failed at line "):
                raise RuntimeError("invalid session directory did not fail cleanly")

        cmd = [shutil.which("env"), f"PHPC_SESSION_DIR={sessions}", *command]
        replaced = False
        try:
            with worker("replacement", cmd, key=key) as client:
                jar = request(client, "/who", {}, 200, dict(before=None, after=None, visit=1, rotated=False))
                sessions.rename(base / "retired")
                sessions.mkdir(mode=0o700)
                replaced = True
                request(client, "/who", jar, 200, dict(before=None, after=None, visit=2, rotated=False))
        except http.client.RemoteDisconnected:
            if replaced:
                return
            raise
        raise RuntimeError("continued after losing the session directory")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_auth_php", type=Path, metavar="STOCK_AUTH_PHP")
    parser.add_argument("standalone", type=Path, metavar="STANDALONE")
    args = parser.parse_args()
    label = "setup"
    try:
        stock = [shutil.which("php"), "-n", args.stock_auth_php.resolve(strict=True)]
        standalone = [args.standalone.resolve(strict=True)]
        for label, first, second in (("stock", stock, stock), ("standalone", standalone, standalone),
                                     ("mixed", stock, standalone)):
            run(label, first, second)
        for label, command in (("stock", stock), ("standalone", standalone)):
            check_directory(command)
            print(f"{label}: directory checks passed", flush=True)
    except Exception as error:
        # Protocol and decoding exceptions can contain raw headers or bodies.
        raise SystemExit(f"{label}: shared auth failed ({type(error).__name__})") from None


if __name__ == "__main__":
    main()

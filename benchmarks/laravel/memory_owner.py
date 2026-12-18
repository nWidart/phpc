"""Own a private Laravel memory store for the lifetime of a worker group."""
from contextlib import contextmanager
import os
import select
import signal
import subprocess
import tempfile
import time


def _ready(proc):
    deadline = time.monotonic() + 60
    expected = b"ready\n"
    while expected:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([proc.stdout], [], [], remaining)[0]:
            raise RuntimeError("memory owner startup timed out")
        data = os.read(proc.stdout.fileno(), len(expected))
        if not data or not expected.startswith(data):
            raise RuntimeError("memory owner startup failed")
        expected = expected[len(data):]
    if proc.poll() is not None:
        raise RuntimeError("memory owner exited early")


@contextmanager
def owner(command, directory, key, *, cache=None):
    """Start before workers and stop after all workers have detached."""
    with tempfile.TemporaryDirectory() as state:
        env = dict(PATH="", TMPDIR=cache or state, PHPC_STATE_DIR=state,
                   APP_ENV="probe", APP_DEBUG="false", LOG_CHANNEL="stderr",
                   PHPC_SESSION_DIR=directory, PHPC_SESSION_MEMORY="1", APP_KEY=key)
        proc = subprocess.Popen(
            [*command, "--memory-owner"], env=env, cwd=state, start_new_session=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        with proc.stdin, proc.stdout, proc.stderr:
            try:
                _ready(proc)
                yield
                if proc.poll() is not None:
                    raise RuntimeError("memory owner exited early")
            finally:
                # EOF lets PHP delete its segment even when a worker failed.
                try:
                    out, err = proc.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait(timeout=5)
                    raise RuntimeError("memory owner shutdown timed out") from None
            if proc.returncode or out or err:
                raise RuntimeError("memory owner shutdown failed")

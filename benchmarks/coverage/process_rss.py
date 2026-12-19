"""Fresh-process measurements on macOS and Linux, from the main thread."""
import os
import signal
import subprocess
import sys
import tempfile
import time


def run_once(cmd, *, cwd, env, timeout=30):
    """Return stdout, stderr, launch-to-exit nanoseconds and child peak RSS in bytes."""
    if sys.platform not in ("darwin", "linux"):
        raise RuntimeError("unknown ru_maxrss units on this platform")
    if signal.getitimer(signal.ITIMER_REAL)[0]:
        raise RuntimeError("process timer already in use")

    def expired(*_):
        raise subprocess.TimeoutExpired(cmd, timeout)

    # Regular files keep large traces from filling a pipe during the blocking wait.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        previous = signal.signal(signal.SIGALRM, expired)
        try:
            start = time.perf_counter_ns()
            child = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                     stdout=out, stderr=err)
            try:
                remaining = timeout - (time.perf_counter_ns() - start) / 1e9
                if remaining <= 0:
                    expired()
                signal.setitimer(signal.ITIMER_REAL, remaining)
                _, status, usage = os.wait4(child.pid, 0)
                elapsed = time.perf_counter_ns() - start
                child.returncode = os.waitstatus_to_exitcode(status)
            except BaseException:
                child.kill()
                child.wait()
                raise
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
        finally:
            signal.signal(signal.SIGALRM, previous)
        out.seek(0)
        err.seek(0)
        if child.returncode:
            raise subprocess.CalledProcessError(child.returncode, cmd, out.read(), err.read())
        peak = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        return out.read(), err.read(), elapsed, peak

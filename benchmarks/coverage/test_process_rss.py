import os
import signal
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from process_rss import run_once


def launch(code, **kwargs):
    return run_once([sys.executable, "-S", "-c", code], cwd=".", env={}, **kwargs)


class ProcessRSS(unittest.TestCase):
    def test_large_streams(self):
        out, err, elapsed, peak = launch(
            "import sys; sys.stdout.buffer.write(b'x' * 200000); sys.stderr.buffer.write(b'y' * 200000)")
        self.assertEqual((out, err), (b"x" * 200000, b"y" * 200000))
        self.assertGreater(elapsed, 0)
        self.assertGreater(peak, 0)

    def test_independent_peaks_and_units(self):
        wait4 = os.wait4
        peaks = iter([4000, 1000])

        def measured(pid, flags):
            child, status, _ = wait4(pid, flags)
            return child, status, SimpleNamespace(ru_maxrss=next(peaks))

        with patch("process_rss.os.wait4", measured):
            observed = [launch("pass")[3] for _ in range(2)]
        self.assertEqual(observed, [4000, 1000] if sys.platform == "darwin" else [4096000, 1024000])

    def test_failure_retains_exit_status_and_diagnostics(self):
        with self.assertRaises(subprocess.CalledProcessError) as failed:
            launch("import sys; print('out'); print('err', file=sys.stderr); sys.exit(7)")
        e = failed.exception
        self.assertEqual((e.returncode, e.output, e.stderr), (7, b"out\n", b"err\n"))

    def test_timeout_reaps_child_and_restores_alarm(self):
        previous = signal.getsignal(signal.SIGALRM)
        with patch("process_rss.os.wait4", wraps=os.wait4) as wait:
            with self.assertRaises(subprocess.TimeoutExpired):
                launch("import time; time.sleep(10)", timeout=0.25)
        pid, flags = wait.call_args.args
        self.assertEqual(flags, 0)
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0, 0))
        self.assertEqual(launch("print('ok')")[0], b"ok\n")


if __name__ == "__main__":
    unittest.main()

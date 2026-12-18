"""Run directly with Python 3.9+ from the repository root."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import diagnose as d

WINDOW = b"window 1000 10000 20000 50000\n"
ROWS = b"helper 0 2 300 1 50 0\nhelper 1 0 0 0 0 1\n"
TRACE = (b"phpc_native_0 native\n" * 2 + b"phpc_native_0 fallback\nphpc_native_1 replay\n")
EVENTS = d.dispatch(TRACE, 2)
COMPILER = d.ROOT / "target/release/phpc"


class Accounting(unittest.TestCase):
    def test_denominator_and_replay(self):
        result = d.report(WINDOW + ROWS, 2, EVENTS)
        self.assertEqual((result["native_share"], result["fallback_share"]), (0.3, 0.05))
        self.assertEqual((result["native"], result["fallback"], result["replay"]), (2, 1, 1))
        self.assertEqual(result["remainder_ns"], 650)
        self.assertEqual(result["calibration"], dict(samples=10000, empty_mean_ns=2,
                                                     pair_loop_mean_ns=5))

    def test_empty_and_below_resolution(self):
        result = d.report(WINDOW, 0, Counter())
        self.assertEqual(result["remainder_ns"], 1000)
        self.assertEqual(result["helpers"], [])
        tiny = d.report(WINDOW + b"helper 0 1 0 0 0 0\n", 1, Counter({(0, "native"): 1}))
        self.assertEqual(tiny["native_share"], 0)

    def test_missing_extra_swapped_and_unknown_dispatches(self):
        for trace in (b"", TRACE[21:], TRACE + TRACE, TRACE.replace(b"_0", b"_1"),
                      TRACE.replace(b"replay", b"fallback"), TRACE + b"phpc_native_2 native\n",
                      TRACE + b"unexpected diagnostic\n"):
            with self.subTest(trace=trace), self.assertRaises(d.DiagnosticError):
                d.report(WINDOW + ROWS, 2, d.dispatch(trace, 2))

    def test_invalid_records_bounds_and_calibration(self):
        for data in (b"", WINDOW, WINDOW + ROWS + ROWS, WINDOW + ROWS.replace(b"helper 1", b"helper 0"),
                     WINDOW + ROWS.replace(b"300", b"951"), WINDOW + ROWS.replace(b"50", b"-1"),
                     WINDOW + ROWS.replace(b"0 0 1\n", b"0 1 1\n"), WINDOW + ROWS + TRACE,
                     WINDOW.replace(b" 1000 ", b" 0 ") + ROWS,
                     WINDOW.replace(b"50000", b"19999") + ROWS):
            with self.subTest(data=data), self.assertRaises(d.DiagnosticError):
                d.report(data, 2, EVENTS)

    def test_empty_traces_cannot_pass_positive_controls(self):
        for entry in ("control.php", "loop.php", "replay.php"):
            with self.assertRaises(d.DiagnosticError):
                d.check_control(entry, "default", 0, Counter())

    def test_generated_layout_drift(self):
        for source in (d.TABLE, "PHP_FUNCTION(phpc_native_0) {",
                       "PHP_FUNCTION(phpc_native_1) {\n" + d.TABLE,
                       'PHP_FUNCTION(phpc_native_0) {\n"unknown replay\\n"\n' + d.TABLE):
            with self.assertRaises(d.DiagnosticError):
                d.instrument(source, 1)

    def test_failed_process_output_drift_and_diagnostics_are_redacted(self):
        for code in ("print('sensitive')", "import sys; sys.exit('sensitive')",
                     "import sys; print('sensitive', file=sys.stderr)"):
            with self.assertRaises(d.DiagnosticError) as failure:
                d.run([sys.executable, "-c", code], oracle=b"")
            self.assertNotIn("sensitive", str(failure.exception))


@unittest.skipUnless(COMPILER.is_file(), "build release phpc for live checks")
class Live(unittest.TestCase):
    def test_nested_helper_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "build"
            d.run([COMPILER, "build", d.HERE / "loop.php", out])
            # Simulate re-entry in a future backend. It must fail before accounting.
            source = out / "native.c"
            marker = "PHP_FUNCTION(phpc_native_0) {"
            source.write_text(source.read_text().replace(marker, marker + """
    static bool entered;
    if (!entered) {
        entered = true;
        zif_phpc_native_0(INTERNAL_FUNCTION_PARAM_PASSTHRU);
    }"""))
            module = d.compile_probe(out, 1)
            p = subprocess.run([*d.extensions(module), "-r", d.TIMED, "--", out / "main.php"],
                               capture_output=True, timeout=30, env={"PATH": os.environ["PATH"]})
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(b"invalid nesting", p.stderr)
            self.assertNotIn(b"window ", p.stderr)

    @unittest.skipUnless((d.APPS / "vendor/composer/installed.json").is_file(),
                         "install the coverage fixtures for the matrix")
    def test_matrix(self):
        with patch.dict(os.environ, PHPC_TRACE="1", PHPC_COST_MODEL="1"):
            results = d.matrix(COMPILER)["diagnostics"]
        self.assertEqual(set(results), {"control.php", "loop.php", "zero.php", "replay.php",
                                         "monolog.php", "php-parser.php", "psr7.php", "targets.php"})
        for mode, successes in (("default", 2), ("cost_model", 1)):
            self.assertGreater(results["loop.php"][mode]["native_ns"], 0)
            self.assertEqual(results["zero.php"][mode]["helpers"], [])
            self.assertEqual(results["control.php"][mode]["native"], successes)
            self.assertEqual(results["control.php"][mode]["fallback"], 1)
            self.assertEqual(results["replay.php"][mode]["replay"], 1)
        for text in ("orders.csv", "createAction", "total_cents", "TypeError", str(d.ROOT)):
            self.assertNotIn(text, json.dumps(results))


if __name__ == "__main__":
    unittest.main()

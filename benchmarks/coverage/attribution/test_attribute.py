"""Synthetic attribution contracts and an optional one-pair release smoke test."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import attribute as a

WINDOW = b"window 1000 10000 20000 50000\n"
ROWS = b"helper 0 2 300 1 50 0\nhelper 1 0 0 0 0 1\n"
EVENTS = Counter({(0, "native"): 2, (0, "fallback"): 1, (1, "replay"): 1})


class Accounting(unittest.TestCase):
    def test_partition_and_signed_observer_delta(self):
        row = a.account(WINDOW + ROWS, 2, EVENTS, 1600, 1500)
        self.assertEqual(row["uninstrumented_wall_ns"], 1600)
        self.assertEqual(row["observer_delta_ns"], -100)
        self.assertEqual(row["outside_window_ns"], 500)
        self.assertEqual((row["native_ns"], row["failed_attempt_ns"], row["remainder_ns"]),
                         (300, 50, 650))
        self.assertEqual((row["native_share"], row["failed_attempt_share"], row["remainder_share"]),
                         (0.30, 0.05, 0.65))
        self.assertEqual(row["calibration"]["pair_loop_mean_ns"], 5)
        self.assertIsNone(row["guard_only_ns"])
        self.assertIsNone(row["php_fallback_ns"])
        self.assertEqual(row["helpers"][0]["failed_attempt_ns"], 50)
        self.assertEqual(row["helpers"][1], dict(id=1, native_calls=0, native_ns=0,
                                                 failed_attempts=0, failed_attempt_ns=0, replays=1))

    def test_silent_build_and_sub_tick_attempt(self):
        row = a.account(WINDOW, 0, Counter(), 100, 1100)
        self.assertEqual(row["helpers"], [])
        self.assertEqual(row["remainder_share"], 1)
        self.assertEqual(row["observer_delta_ns"], 1000)
        row = a.account(WINDOW + b"helper 0 1 0 0 0 0\n", 1, Counter({(0, "native"): 1}), 100, 1100)
        self.assertEqual((row["native_calls"], row["native_share"]), (1, 0))

    def test_impossible_bounds_and_count_drift(self):
        for data, normal, observed in (
            (WINDOW + ROWS, 0, 1200), (WINDOW + ROWS, 1000, 999),
            (WINDOW.replace(b" 1000 ", b" 0 ") + ROWS, 1000, 1200),
            (WINDOW + ROWS.replace(b"300", b"951"), 1000, 1200),
            (WINDOW + ROWS.replace(b"1 50", b"0 0"), 1000, 1200),
            (WINDOW + ROWS.replace(b"0 0 1\n", b"0 0 0\n"), 1000, 1200),
            (WINDOW + ROWS + b"warning\n", 1000, 1200),
        ):
            with self.subTest(data=data, normal=normal, observed=observed), self.assertRaises(a.Error):
                a.account(data, 2, EVENTS, normal, observed)

    def test_pair_keeps_both_orders_and_oracles(self):
        for first in (False, True):
            with patch.object(a.probe, "run", return_value=WINDOW) as run, \
                    patch.object(a, "perf_counter_ns", side_effect=[0, 1200, 1500, 3000]):
                row = a.pair("plain", "timed", b"oracle", 0, Counter(), first)
            self.assertEqual(row["probe_first"], first)
            self.assertEqual(row["observer_delta_ns"], -300 if first else 300)
            self.assertEqual([call.args[0] for call in run.call_args_list],
                             ["timed", "plain"] if first else ["plain", "timed"])
            for call in run.call_args_list:
                self.assertEqual(call.kwargs, dict(oracle=b"oracle", diagnostic=call.args[0] == "timed"))


class Proofs(unittest.TestCase):
    def test_fallback_is_required_even_if_native_results_match(self):
        entry = "control.php"
        kernels = {0: (entry, 12, "doublePositive")}
        trace = b"phpc_native_0 native\nphpc_native_0 fallback\n"
        self.assertEqual(a.verify(entry, "cost_model", kernels, trace)[0, "fallback"], 1)
        for bad in (b"", trace.splitlines(keepends=True)[0], trace[::-1],
                    trace.replace(b"fallback", b"native"), trace.replace(b"fallback", b"replay"),
                    trace.replace(b"_0", b"_1"), trace + b"warning\n"):
            with self.subTest(trace=bad), self.assertRaises(a.Error):
                a.verify(entry, "cost_model", kernels, bad)

    def test_dynamic_selects_both_arrows_or_neither(self):
        entry = "dynamic.php"
        kernels = {0: (entry, 7, "{closure}@7:108"), 1: (entry, 8, "{closure}@8:173")}
        mul, add = b"phpc_native_1 native\n", b"phpc_native_0 native\n"
        trace = (mul + add) * 257
        self.assertEqual(a.verify(entry, "default", kernels, trace)[1, "native"], 257)
        self.assertFalse(a.verify(entry, "cost_model", {}, b""))
        for mode, plan, data in (("cost_model", kernels, b""), ("cost_model", {}, add),
                                 ("default", {}, b""), ("default", kernels, (add + mul) * 257),
                                 ("default", {0: kernels[0]}, trace), ("default", kernels, b"")):
            with self.subTest(mode=mode, plan=plan), self.assertRaises(a.Error):
                a.verify(entry, mode, plan, data)

    def test_zero_and_positive_controls_detect_joint_trace_and_probe_loss(self):
        for entry in ("loop.php", "replay.php", "monolog.php", "arithmetic.php"):
            with self.subTest(entry=entry), self.assertRaises(a.Error):
                a.verify(entry, "default", {}, b"")
        with self.assertRaises(a.Error):
            a.verify("zero.php", "default", {0: ("zero.php", 5, "phpc_native_0")}, b"")

    def test_exit_output_and_diagnostics_fail_closed(self):
        for observed in (False, True):
            diagnostics = WINDOW if observed else b""
            for code, out, err, message in (
                (1, b"ok", diagnostics, "child exited"),
                (0, b"secret", diagnostics, "stock stdout mismatch"),
                (0, b"ok", b"secret", "timing record" if observed else "unexpected diagnostics"),
            ):
                bad = subprocess.CompletedProcess([], code, out, err)
                good = subprocess.CompletedProcess([], 0, b"ok", b"" if observed else WINDOW)
                with self.subTest(message=message, observed=observed), \
                        patch.object(a.probe.subprocess, "run", side_effect=[bad, good]), \
                        self.assertRaisesRegex(a.Error, message) as failure:
                    a.pair("plain", "timed", b"ok", 0, Counter(), observed)
                self.assertNotIn("secret", str(failure.exception))

    def test_stock_cannot_silently_drop_fallback_output_or_batch_work(self):
        for entry in ("control.php", "replay.php", *a.BATCH):
            with self.subTest(entry=entry), patch.object(a.probe, "run", return_value=b"3\n"), \
                    self.assertRaises(a.Error):
                a.stock(Path(entry))

    def test_reject_mismatched_vendor_before_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            (src / "vendor/composer").mkdir(parents=True)
            (src / "vendor/composer/installed.json").write_text('{"packages":[]}')
            (src / "composer.lock").write_bytes((a.probe.APPS / "composer.lock").read_bytes())
            with patch.object(a.probe, "fixtures", return_value=src), self.assertRaises(a.Error):
                a.fixtures(src)


@unittest.skipUnless(a.COMPILER.is_file(), "build release phpc to run the smoke test")
class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = dict(os.environ, PHPC_TRACE="1", PHPC_COST_MODEL="1")
        proc = subprocess.run([sys.executable, "-B", a.HERE / "attribute.py"],
                              capture_output=True, env=env, timeout=300)
        cls.proc = proc

    def test_one_pair_per_build(self):
        proc = self.proc
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b"")
        for secret in (b"orders.csv", b"createAction", b"total_cents", str(a.HERE).encode()):
            self.assertNotIn(secret, proc.stdout)
        document = json.loads(proc.stdout)
        self.assertEqual(document["schema_version"], 1)
        self.assertEqual([case["entry"] for case in document["cases"]], list(a.ENTRIES))
        samples = {}
        for case in document["cases"]:
            self.assertEqual([build["policy"] for build in case["builds"]], list(a.MODES))
            for build in case["builds"]:
                row, = build["samples"]
                samples[case["entry"], build["policy"]] = row
                self.assertEqual(len(row["helpers"]), len(build["symbols"]))
                self.assertEqual(row["window_ns"] + row["outside_window_ns"], row["instrumented_wall_ns"])
                self.assertEqual(row["window_ns"],
                                 row["native_ns"] + row["failed_attempt_ns"] + row["remainder_ns"])
        for policy in a.MODES:
            self.assertEqual(samples["loop.php", policy]["native_calls"], 1)
            self.assertEqual(samples["zero.php", policy]["helpers"], [])
            self.assertEqual(samples["control.php", policy]["failed_attempts"], 1)
            self.assertEqual(samples["replay.php", policy]["replays"], 1)
        self.assertEqual(samples["dynamic.php", "default"]["native_calls"], 514)
        self.assertEqual(samples["dynamic.php", "cost_model"]["helpers"], [])

    def test_schema(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("install jsonschema to validate the live document")
        jsonschema.validate(json.loads(self.proc.stdout), json.loads((a.HERE / "schema.json").read_text()))


if __name__ == "__main__":
    unittest.main()

"""Checks for the single-call harness. The end-to-end cases skip without php and a release phpc."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402

GOOD = dict(opcache=False, cached=False, jit=False, timer_ns=[0, 41], first_ns=500, first_result=5,
            control_checksums=[20, 20], checksums=[50, 50], control_ns=[30], case_ns=[90])


class Contract(unittest.TestCase):
    def test_round_order_balances_positions(self):
        units = ["a", "b", "c", "d"]
        seen = {u: set() for u in units}
        for index in range(2 * len(units) * 2):
            order = run.round_order(units, index)
            self.assertEqual(sorted(order), units)
            for position, unit in enumerate(order):
                seen[unit].add(position)
        self.assertTrue(all(len(p) == len(units) for p in seen.values()))

    def test_nearest_rank(self):
        row = run.percentiles(list(range(1, 21)))
        self.assertEqual((row["n"], row["p50"], row["p95"], row["p99"], row["p100"]), (20, 10, 19, 20, 20))
        self.assertEqual(run.percentiles([]), {"n": 0})

    def test_expected_trace(self):
        self.assertEqual(run.expected_trace("phpc_native_0", "build", "native", 2),
                         b"phpc_native_0 native\n" * 2)
        self.assertEqual(run.expected_trace("phpc_native_0", "build", "fallback", 1),
                         b"phpc_native_0 fallback\n")
        for variant, case in [("build", "ordinary"), ("build", "none"), ("stock", "native")]:
            self.assertEqual(run.expected_trace("phpc_native_0", variant, case, 3), b"")

    def test_validate_accepts_matching_report(self):
        self.assertIs(run.validate(dict(GOOD), "plain", "native", 1, 1, 10)["first_result"], 5)

    def test_validate_rejects_mismatches(self):
        bad = [dict(checksums=[50, 49]), dict(first_result=100), dict(opcache=True),
               dict(control_checksums=[20]), dict(case_ns=[0]), dict(first_ns=None), dict(timer_ns=[])]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(ValueError):
                run.validate({**GOOD, **change}, "plain", "native", 1, 1, 10)
        with self.assertRaises(ValueError):
            run.validate(dict(GOOD), "plain", "native", 1, 1, 11)
        none = {**GOOD, "first_ns": None, "first_result": None, "control_checksums": [], "checksums": [],
                "control_ns": [], "case_ns": []}
        run.validate(none, "plain", "none", 0, 0, 0)
        with self.assertRaises(ValueError):
            run.validate({**none, "first_result": 5}, "plain", "none", 0, 0, 0)

    def test_raw_samples_stay_outside_repository(self):
        with self.assertRaises(ValueError):
            run.private_output(run.HERE / "raw.json")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run.private_output(Path(tmp) / "raw.json"), (Path(tmp) / "raw.json").resolve())


PHPC = Path(os.environ.get("PHPC_BINARY", run.REPO / "target/release/phpc"))


@unittest.skipUnless(PHPC.is_file() and shutil.which("php"), "needs php and a release phpc")
class EndToEnd(unittest.TestCase):
    def main(self, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "raw.json"
            with patch("sys.stdout"):
                code = run.main(["--output", str(out), "--phpc", str(PHPC), "--modes", "plain",
                                 "--cold", "2", "--rounds", "2", "--warmups", "1", "--samples", "2",
                                 "--calls", "300", *extra])
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)
            return code, json.loads(out.read_text())

    def test_smoke(self):
        code, report = self.main()
        self.assertEqual(code, 0, report.get("error") or report["modes"]["plain"].get("preflight_error"))
        group = report["modes"]["plain"]
        self.assertEqual(group["proof"]["build/native"], dict(calls=515, trace_lines=515, outcome="native"))
        self.assertEqual(group["proof"]["build/fallback"], dict(calls=515, trace_lines=515, outcome="fallback"))
        self.assertEqual(group["proof"]["build/ordinary"]["trace_lines"], 0)
        for key, row in group["raw"]["warm"].items():
            self.assertEqual(len(row["case_ns"]), 4, key)
        for key, row in group["raw"]["cold"].items():
            self.assertEqual(len(row["process_ns"]), 2, key)
            self.assertEqual(len(row["first_call_ns"]), 0 if key.endswith("/none") else 2, key)

    def test_wrong_dispatch_fails_before_timing(self):
        prepare = run.Harness.prepare

        def mislabel(self, report):
            prepare(self, report)
            self.trace_id = "phpc_native_9"

        with patch.object(run.Harness, "prepare", mislabel):
            code, report = self.main()
        self.assertEqual(code, 1)
        self.assertIn("phpc_native_0 native", report["modes"]["plain"]["preflight_error"])
        self.assertNotIn("raw", report["modes"]["plain"])


if __name__ == "__main__":
    unittest.main()

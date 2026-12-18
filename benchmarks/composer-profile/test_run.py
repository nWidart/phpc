import json
import unittest
from unittest.mock import patch
from subprocess import CompletedProcess

import run
import summarize


class Comparison(unittest.TestCase):
    def test_distinct_inputs(self):
        for train, cases in run.inputs().values():
            self.assertNotIn(train, cases.values())
            self.assertEqual(len(set(cases.values())), len(cases))

    def test_batch_checks_every_output_and_warmup(self):
        valid = [123, ["ok"] * 10, ["ok"] * 2]
        self.assertEqual(run.check_batch(json.dumps(valid), b"ok", 2), 123)
        for data in ([0, *valid[1:]], [123, ["ok"] * 9, valid[2]],
                     [123, valid[1], ["bad", "ok"]], [123, valid[1], ["ok"]]):
            with self.assertRaises(ValueError):
                run.check_batch(json.dumps(data), b"ok", 2)

    def test_failed_or_noisy_cold_run(self):
        for status, stdout, stderr in ((1, b"ok", b""), (0, b"ok", b"warning"), (0, b"x", b"")):
            with patch("run.subprocess.run", return_value=CompletedProcess([], status, stdout, stderr)):
                with self.assertRaises(ValueError):
                    run.sample([], b"ok", 2)

    def test_missing_native_event_is_fatal(self):
        calls = {("rates.php", 6, r"Shipping\domestic"): 1}
        kernels = {0: ("rates.php", 6, r"Shipping\domestic")}
        with self.assertRaisesRegex(ValueError, "dispatch count mismatch"):
            run.coverage.coverage("rates.php", calls, kernels, run.Counter())

    def test_overflow_requires_fallback_and_identical_message(self):
        builds = dict.fromkeys(run.MODES, (run.HERE, [], {}))
        error = b"TypeError: Shipping\\domestic(): overflow"
        stock = CompletedProcess([], 0, error, b"")
        for stdout, stderr in ((error, b""), (error + b"!", b"phpc_native_0 fallback\n")):
            compiled = CompletedProcess([], 0, stdout, stderr)
            with patch("run.coverage.run", side_effect=[stock, compiled]):
                with self.assertRaises(ValueError):
                    run.overflow(builds)

    def test_preserve_mode_order_and_units(self):
        row = dict(order=["profiled", "stock", "default"],
                   samples={"case": [[2000000, 4000], [1000000, 3000], [3000000, 2000]]})
        data = {"batch": 2, "rounds": [row]}
        self.assertEqual(summarize.samples(data, "case", 0), dict(stock=[1], default=[3], profiled=[2]))
        self.assertEqual(summarize.samples(data, "case", 1), dict(stock=[1.5], default=[1], profiled=[2]))
        row["order"][0] = "stock"
        with self.assertRaises(ValueError):
            summarize.samples(data, "case", 0)

    def test_previous_samples_require_both_profile_policies(self):
        row = dict(order=["previous", "profiled", "stock", "default"],
                   samples={"case": [[1, 12000], [1, 4000], [1, 3000], [1, 2000]]})
        data = {"batch": 2, "rounds": [row], "previous_sha256": "abc"}
        self.assertEqual(summarize.samples(data, "case", 1),
                         dict(stock=[1.5], default=[1], profiled=[2], previous=[6]))
        row["order"][0] = "profiled"
        with self.assertRaises(ValueError):
            summarize.samples(data, "case", 1)

    def test_nearest_rank_tail(self):
        self.assertEqual(summarize.distribution(range(30, 0, -1)), (15.5, 29, 30))


if __name__ == "__main__":
    unittest.main()

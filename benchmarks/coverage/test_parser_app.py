import json
import subprocess
import unittest
from unittest.mock import patch

import parser_app as bench


class ParserApp(unittest.TestCase):
    def test_schedule_balances_positions_and_adjacent_pairs(self):
        for names in (bench.VARIANTS, list(bench.CASES)):
            orders = [bench.schedule(names, i) for i in range(24)]
            for position in zip(*orders):
                for name in names:
                    self.assertEqual(position.count(name), 4)
            for a in names:
                for b in names:
                    if a != b:
                        self.assertEqual(sum((a, b) in zip(o, o[1:]) for o in orders), 4)

    def test_exact_native_count_and_fail_closed(self):
        good = dict(ns=400, checksum=bench.INDEX, count=331, files=46)
        trace = b"phpc_native_0 native\n" * 138
        with patch("parser_app.subprocess.run") as run:
            def sample(stderr=trace, status=0, **changes):
                run.return_value = subprocess.CompletedProcess(
                    [], status, json.dumps({**good, **changes}).encode(), stderr)
                return bench.sample(["app"], "embedded_native", "fresh", b"[]", 46, True)

            self.assertEqual(sample()[1], 200)
            for args in (dict(stderr=b""), dict(stderr=trace + b"phpc_native_0 fallback\n"),
                         dict(status=1), dict(files=45), dict(checksum="wrong"), dict(ns=0)):
                with self.subTest(args=list(args)), self.assertRaises((RuntimeError, ValueError)):
                    sample(**args)

    def test_medians_use_pairs_and_nearest_rank(self):
        self.assertEqual(bench.stats(list(range(1, 25))), {"p50": 12.5, "p95": 23, "max": 24})
        rows = [dict.fromkeys(bench.VARIANTS, n) for n in (10, 20, 100)]
        for row, value in zip(rows, (5, 25, 50)):
            row["embedded_native"] = value
        pairs = bench.summarize({"fresh": rows})["fresh"]["paired"]
        self.assertEqual(pairs["embedded_native_vs_embedded_vm"], {"wins": 2, "median_percent": -50})


if __name__ == "__main__":
    unittest.main()

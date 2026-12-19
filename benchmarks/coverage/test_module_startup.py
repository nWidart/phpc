import collections
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import module_startup as bench


class Startup(unittest.TestCase):
    def test_positions_and_predecessors_are_balanced(self):
        for offset in range(len(bench.CASES)):
            rows = [bench.order(i + offset) for i in range(10)]
            for column in zip(*rows):
                self.assertEqual(collections.Counter(column), dict.fromkeys(bench.VARIANTS, 2))
            pairs = collections.Counter(pair for row in rows for pair in zip(row, row[1:]))
            self.assertEqual(pairs, {(a, b): 2 for a in bench.VARIANTS for b in bench.VARIANTS if a != b})

    def test_paired_savings_and_tails(self):
        rows = [dict.fromkeys(bench.VARIANTS, [i, 42]) for i in range(1, 21)]
        for row in rows:
            row["uniform"] = [10, 20]
        summary = bench.summarize(rows)["static"]
        self.assertEqual(summary["ns"], [10.5, 19, 20])
        self.assertEqual(summary["rss_bytes"], [42, 42, 42])
        self.assertEqual(summary["wins_vs_uniform"], 9)
        self.assertAlmostEqual(summary["median_saving_vs_uniform"], -.05)

    def test_wrong_output_diagnostics_or_zero_peak_fail(self):
        out = bench.apps.EXPECTED["json"]
        with tempfile.TemporaryDirectory() as root:
            for stdout, stderr, peak in [(b"", b"", 42), (out, b"warning", 42), (out, b"", 0)]:
                with patch.object(bench, "run_once", return_value=(stdout, stderr, 10, peak)):
                    with self.assertRaises(ValueError):
                        bench.sample(Path(root), Path("php"), "static", "json", "key")

    def test_divergent_vm_traces_abort_before_timing(self):
        with patch.object(bench, "sample", side_effect=[None, b"a", b"a", b"b", b"a"]):
            with self.assertRaisesRegex(ValueError, "traces differ"):
                bench.measure(None, None, None, 10)

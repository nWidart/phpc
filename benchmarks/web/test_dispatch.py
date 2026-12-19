import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import dispatch


class DispatchTest(unittest.TestCase):
    def test_trace_requires_real_kernel_native_order_and_compiled_view(self):
        lines = ["phpc_vm public/index.php", "phpc_vm " + dispatch.VM["laravel"],
                 "phpc_native_1 native", "phpc_native_0 native"]
        view = ["phpc_vm resources/views/quote.blade.php"]
        self.assertEqual(dispatch.validate_trace("json", lines)["vm_loads"], 2)
        self.assertEqual(dispatch.validate_trace("blade", lines + view)["vm_loads"], 3)
        for trace in (lines[1:], lines[:1] + lines[2:], lines[:2] + lines[:1] + lines[2:],
                      lines[:2] + lines[:1:-1], lines[:-1] + ["phpc_native_0 fallback"],
                      lines + ["unexpected stderr"], lines + view):
            with self.assertRaises(ValueError):
                dispatch.validate_trace("json", trace)
        with self.assertRaises(ValueError):
            dispatch.validate_trace("blade", lines)
        with self.assertRaises(ValueError):
            dispatch.validate_trace("compute", ["phpc_vm index.php"])

    def test_round_order_and_paired_rates(self):
        self.assertEqual(len(set(dispatch.ORDERS)), 6)
        for position in range(3):
            for variant in dispatch.VARIANTS:
                self.assertEqual(sum(row[position] == variant for row in dispatch.ORDERS), 2)
        rows = [dict(clang=(2000, [1800]), call=(c, [c]), hybrid=(h, [h]))
                for c, h in [(2000, 1000), (6000, 3000), (4000, 5000)]]
        report = dispatch.aggregate(rows)
        self.assertEqual(report["call"]["hybrid_wins"], 2)
        self.assertEqual(report["call"]["hybrid_gain_pct"], 100)
        self.assertEqual(report["hybrid"]["latency"]["max_us"], 5)
        self.assertEqual(report["call"]["median_rps"], 250000)

    def test_storage_order_and_gain_keep_the_other_factor_fixed(self):
        orders = dispatch.STORAGE_ORDERS
        edges = [(a, b) for order in orders for a, b in zip(order, order[1:])]
        self.assertEqual(len(set(edges)), 12)
        for position in range(4):
            self.assertEqual({order[position] for order in orders}, set(dispatch.STORAGE))
        row = dict(call=(800, [800]), hybrid=(400, [400]),
                   call_selected=(200, [200]), hybrid_selected=(160, [160]))
        report = dispatch.aggregate([row])
        self.assertEqual(report["call"]["hybrid_gain_pct"], 100)
        self.assertEqual(report["call"]["call_selected_gain_pct"], 300)
        self.assertEqual(report["hybrid"]["hybrid_selected_gain_pct"], 150)
        self.assertEqual(report["call_selected"]["hybrid_selected_gain_pct"], 25)

    @patch("dispatch.run")
    def test_client_must_deliver_all_valid_samples(self, run):
        for samples in ([1], [True, 1], [0, 1], [-1, 1], [1, 11], [1, 2, 3]):
            output = json.dumps(dict(wall_ns=10, samples_ns=samples))
            run.return_value = subprocess.CompletedProcess([], 0, output, b"")
            with self.assertRaises(ValueError):
                dispatch.drive(Path("."), 1234, "json", 2, 1)


if __name__ == "__main__":
    unittest.main()

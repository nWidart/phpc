import itertools
import unittest

import dispatch_apps as bench


class DispatchApps(unittest.TestCase):
    def test_schedule_balances_positions_and_predecessors(self):
        for case in range(len(bench.CASES)):
            orders = [bench.order(i + case + i // 4) for i in range(24)]
            for position in zip(*orders):
                for name in bench.VARIANTS:
                    self.assertEqual(position.count(name), 6)
            for pair in itertools.permutations(bench.VARIANTS, 2):
                self.assertEqual(sum(pair in zip(row, row[1:]) for row in orders), 6)

    def test_checks_every_request_and_view_including_warmup(self):
        kernel = b"phpc_vm vendor/laravel/framework/src/Illuminate/Foundation/Http/Kernel.php\n"
        native = b"phpc_native_1 native\nphpc_native_0 native\n"
        view = b"phpc_vm resources/views/quote.blade.php\n"
        full = kernel + (native + view) * 3 + b"250\n"
        self.assertEqual(bench.validate(full, "laravel", "warm_blade", 2, True), 125)
        for missing in (kernel, native, view, b"250\n"):
            with self.assertRaises(ValueError):
                bench.validate(full.replace(missing, b"", 1), "laravel", "warm_blade", 2, True)
        with self.assertRaises(ValueError):
            bench.validate(full, "laravel", "warm_json", 2, True)

    def test_rejects_replay_and_stray_diagnostics(self):
        vm = b"phpc_vm vendor/monolog/monolog/src/Monolog/Logger.php\n"
        native = b"phpc_native_0 native\n"
        expected = vm + native * 14 + b"120\n"
        self.assertEqual(bench.validate(expected, "monolog", "warm_monolog", 2, True), 60)
        with self.assertRaises(ValueError):
            bench.validate(expected.replace(native, b"phpc_native_0 fallback\n", 1),
                           "monolog", "warm_monolog", 2, True)
        for diagnostic in (b"0\n", b"-1\n", b"100\n200\n", b"Warning\n20\n", b"20", expected):
            with self.assertRaises(ValueError):
                bench.validate(diagnostic, "monolog", "warm_monolog", 2, False)
        with self.assertRaises(ValueError):
            bench.validate(vm, "monolog", "monolog", 0, False)


if __name__ == "__main__":
    unittest.main()

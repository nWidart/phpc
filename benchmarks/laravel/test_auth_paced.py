"""Offline checks for deadline and stall accounting."""
import unittest

from auth_paced import percentiles, summarize


class PacingTest(unittest.TestCase):
    def test_deadlines_include_backlog_and_client_delay(self):
        # Request one blocks the second slot for 1.5 ms. Request two
        # starts another 0.2 ms late and takes only 0.4 ms on the client.
        requests = [(0, 0, 2_500_000), (1_000_000, 2_700_000, 3_100_000)]
        timings = [(2_100_000, 100_000, 50_000, 700_000), (200_000, 30_000, 20_000, 250_000)]
        result = summarize([(requests, timings)], 1000)
        self.assertEqual(result["elapsed_ns"], 3_100_000)
        self.assertEqual(result["over_2ms"]["scheduled"], 2)
        self.assertEqual(result["scheduled_only_over_2ms"], 1)
        self.assertEqual(result["client_and_worker_over_2ms"], 1)
        self.assertEqual(result["worker_stalls_below_1ms_cpu"], 1)
        second = result["slowest_scheduled_ns"][1]
        self.assertEqual(second["backlog"], 1_500_000)
        self.assertEqual(second["wake"], 200_000)
        self.assertEqual(second["worker"], 250_000)
        self.assertEqual(result["percentiles_ns"]["worker"]["p100"], 2_250_000)

    def test_window_and_threshold(self):
        result = summarize([([(0, 0, 2_000_000)], [(1, 2, 3, 5)])], 100)
        self.assertEqual(result["achieved_rps"], 100)
        self.assertEqual(result["over_2ms"]["client"], 0)
        self.assertEqual(percentiles(range(1, 101)), dict(p50=50, p95=95, p99=99, p100=100))

    def test_invalid_or_missing_samples(self):
        for req, worker in [([(3, 2, 4)], [(1, 1, 1, 1)]),
                            ([(1, 2, 4)], []), ([(1, 2, 4)], [(0, 0, 0, 0)])]:
            with self.assertRaises(ValueError):
                summarize([(req, worker)], 100)


if __name__ == "__main__":
    unittest.main()
